// SPDX-License-Identifier: LGPL-2.1-or-later
#include "sync.h"
#include "rimeengine.h"
#include <qiwo-generated/qiwo-rime-sync-native.h>
#include "notifications_public.h"
#include <chrono>
#include <fcitx-utils/standardpaths.h>
#include <filesystem>
#include <cerrno>
#include <csignal>
#include <fcntl.h>
#include <spawn.h>
#include <poll.h>
#include <algorithm>
#include <sys/wait.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <fstream>
#include <sstream>
#include <stdexcept>

extern char **environ;
namespace fcitx::rime {
namespace {
constexpr uint64_t PollInterval = 50000; // 50 ms
constexpr uint64_t NetworkTimeout = 180000000; // 3 minutes total

constexpr uint64_t ControlTimeout = 2000000;
constexpr uint64_t TermGrace = 250000;

std::string safeCString(const char *s) {
    return s ? s : "";
}

void terminateChild(pid_t pid) {
    kill(pid, SIGTERM);
    const auto deadline = now(CLOCK_MONOTONIC) + TermGrace;
    while (now(CLOCK_MONOTONIC) < deadline) {
        auto result = waitpid(pid, nullptr, WNOHANG);
        if (result == pid || (result < 0 && errno != EINTR)) return;
        poll(nullptr, 0, 10);
    }
    kill(pid, SIGKILL);
    while (waitpid(pid, nullptr, 0) < 0 && errno == EINTR) {}
}

bool validDeviceId(const std::string &id) {
    if (id.empty() || id.size() > 128 || id == "." || id == ".."
        || id.front() == '-' || id.back() == '-' || id.find("--") != std::string::npos) return false;
    for (char c : id) {
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) return false;
    }
    return true;
}

void privateFile(const std::filesystem::path &path, const std::string &data) {
    int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd < 0) throw std::runtime_error("identity-write");
    size_t pos = 0;
    while (pos < data.size()) {
        auto n = write(fd, data.data() + pos, data.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { close(fd); std::filesystem::remove(path); throw std::runtime_error("identity-write"); }
        pos += n;
    }
    int result = fsync(fd);
    close(fd);
    if (result) { std::filesystem::remove(path); throw std::runtime_error("identity-write"); }
}
}

QiwoSync::QiwoSync(RimeEngine *engine) : engine_(engine), lastInput_(now(CLOCK_MONOTONIC)) {
    autoSyncTimer_ = engine_->instance()->eventLoop().addTimeEvent(
        CLOCK_MONOTONIC, now(CLOCK_MONOTONIC) + 5000000, 0,
        [this](EventSourceTime *event, uint64_t) {
            autoSyncTick();
            event->setNextInterval(5000000);
            event->setOneShot();
            return true;
        });
}
QiwoSync::~QiwoSync() {
    autoSyncTimer_.reset();
    timer_.reset();
    readinessTimer_.reset();
    if (child_ > 0) terminateChild(child_);
    if (exportFuture_.valid()) exportFuture_.wait();
    if (dictionaryStage()) engine_->api()->join_maintenance_thread();
    cancelled_ = true;
    if (!applyToken_.empty()) acknowledge(false);
    if (!nativeId_.empty()) phase("cancelled");
    if (guardFd_ >= 0) close(guardFd_);
}

std::pair<int, std::string> QiwoSync::control(std::vector<std::string> arguments) const {
    arguments.insert(arguments.begin(), QIWO_SYNC_PROGRAM);
    arguments.insert(arguments.end(), {"--rime-user-dir", userDir_});
    int pipefd[2];
    if (pipe2(pipefd, O_CLOEXEC)) return {-1, {}};
    posix_spawn_file_actions_t actions;
    if (fcntl(pipefd[0], F_SETFL, O_NONBLOCK) < 0 || posix_spawn_file_actions_init(&actions)) {
        close(pipefd[0]);
        close(pipefd[1]);
        return {-1, {}};
    }
    posix_spawn_file_actions_adddup2(&actions, pipefd[1], STDOUT_FILENO);
    posix_spawn_file_actions_addclose(&actions, pipefd[0]);
    posix_spawn_file_actions_addclose(&actions, pipefd[1]);
    posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0);
    posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    std::vector<char*> argv;for (auto &arg : arguments) argv.push_back(arg.data());argv.push_back(nullptr);
    pid_t pid = -1;int rc = posix_spawn(&pid, QIWO_SYNC_PROGRAM, &actions, nullptr, argv.data(), environ);
    posix_spawn_file_actions_destroy(&actions);close(pipefd[1]);
    if (rc) { close(pipefd[0]);return {-1, {}}; }
    std::string output;
    char buffer[4096];
    int status = 0;
    bool completed = false;
    pollfd reader{pipefd[0], POLLIN, 0};
    const auto deadline = now(CLOCK_MONOTONIC) + ControlTimeout;
    while (now(CLOCK_MONOTONIC) < deadline) {
        if (reader.fd >= 0) {
            auto bytes = read(reader.fd, buffer, sizeof(buffer));
            if (bytes > 0) {
                constexpr size_t limit = 1024 * 1024;
                output.append(buffer, std::min(limit - output.size(), static_cast<size_t>(bytes)));
                continue;
            }
            if (bytes == 0) reader.fd = -1;
            else if (errno != EAGAIN && errno != EINTR) break;
        }
        if (reader.fd < 0) {
            auto result = waitpid(pid, &status, WNOHANG);
            if (result == pid) { completed = true; break; }
            if (result < 0 && errno != EINTR) { close(pipefd[0]); return {-1, {}}; }
        }
        if (poll(&reader, 1, 10) < 0 && errno != EINTR) break;
    }
    close(pipefd[0]);
    if (!completed) {
        terminateChild(pid);
        return {-1, {}};
    }
    while (!output.empty() && (output.back() == '\n' || output.back() == '\r')) output.pop_back();
    return {WIFEXITED(status) ? WEXITSTATUS(status) : -1, output};
}
bool QiwoSync::phase(const std::string &value) {
    return nativeId_.empty() || control({"native-task", "--id", nativeId_, "--phase", value}).first == 0;
}
bool QiwoSync::beginNative(const std::string &stage) {
    auto result = control({"native-task", "--owner-pid", std::to_string(getpid()), "--phase", stage});
    if (result.first || result.second.size() != 64) return false;
    nativeId_ = result.second;networkOK_ = true;applyToken_.clear();return true;
}
bool QiwoSync::acknowledge(bool success) {
    if (applyToken_.empty()) return true;
    auto result = control({"apply-state", "--complete", applyToken_, "--outcome", success ? "succeeded" : cancelled_ ? "cancelled" : "failed"});
    applyToken_.clear();return result.first == 0;
}
void QiwoSync::inputActivity() { lastInput_ = now(CLOCK_MONOTONIC); }
bool QiwoSync::quiet() const {
    return !engine_->api()->is_maintenance_mode() && now(CLOCK_MONOTONIC) - lastInput_ >= 5000000 && !composing();
}
bool QiwoSync::dictionaryStage() const { return status_ == "exporting" || status_ == "merging" || status_ == "deploying"; }
std::string QiwoSync::mergePending() {
    if (busy() || !acquireGuard()) return "busy";
    userDir_ = safeCString(engine_->api()->get_user_data_dir());
    if (userDir_.empty()) { finish("failed", "state-unavailable"); return "state-unavailable"; }
    cancelled_ = false;error_.clear();
    if (!beginNative("waiting-merge")) { finish("failed", "state-unavailable");return "state-unavailable"; }
    status_ = "waiting-merge";watch();return "started";
}

unsigned QiwoSync::autoSyncMinutes() {
    auto path = StandardPaths::global().userDirectory(StandardPathsType::PkgConfig)
                / "conf/qiwo-webdav.json";
    int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat meta{};
    if (fstat(fd, &meta) || !S_ISREG(meta.st_mode) || meta.st_uid != getuid()
        || (meta.st_mode & 0077) || meta.st_size <= 0 || meta.st_size > 65536) {
        close(fd); return 0;
    }
    if (cachedConfigSize_ == meta.st_size && cachedConfigInode_ == meta.st_ino
        && cachedConfigTime_.tv_sec == meta.st_mtim.tv_sec && cachedConfigTime_.tv_nsec == meta.st_mtim.tv_nsec) {
        close(fd);
        return cachedMinutes_;
    }
    std::string data(static_cast<size_t>(meta.st_size), '\0');
    size_t offset = 0;
    while (offset < data.size()) {
        auto n = read(fd, data.data() + offset, data.size() - offset);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        offset += n;
    }
    close(fd);
    if (offset != data.size()) return 0;
    // Rime's YAML parser accepts the JSON written atomically by the assistant.
    RimeConfig config{};
    auto *api = engine_->api();
    cachedConfigTime_ = meta.st_mtim;
    cachedConfigSize_ = meta.st_size;
    cachedConfigInode_ = meta.st_ino;
    cachedMinutes_ = 0;
    if (!api->config_load_string(&config, data.c_str())) return 0;
    Bool enabled = 0;
    int minutes = 0;
    bool valid = api->config_get_bool(&config, "enabled", &enabled) && enabled
        && api->config_get_int(&config, "autoSyncMinutes", &minutes)
        && minutes > 0 && minutes <= 10080;
    api->config_close(&config);
    cachedMinutes_ = valid ? static_cast<unsigned>(minutes) : 0;
    return cachedMinutes_;
}

void QiwoSync::autoSyncTick() {
    auto time = now(CLOCK_MONOTONIC);
    autoSyncSchedule_.configure(autoSyncMinutes(), time);
    if (!autoSyncSchedule_.due(time) || busy() || !updateReady()) return;
    auto result = start();
    // Busy/typing is deferred until the next poll; other refusals retry at the
    // configured interval. start() uses the same native lock and sync pipeline.
    if (result != "started" && result != "busy" && result != "rime-busy" && result != "composing")
        autoSyncSchedule_.completed(time);
}

bool QiwoSync::busy() const {
    return status_ == "management" || status_ == "preparing-import" || status_ == "checking" || status_ == "exporting" || status_ == "network"
        || status_ == "waiting-for-idle" || status_ == "waiting-export" || status_ == "waiting-merge" || status_ == "waiting-deploy" || status_ == "merging" || status_ == "deploying"
        || status_ == "cancelling" || status_ == "changing-device-id" || status_ == "updating";
}

bool QiwoSync::updateReady() const {
    auto *api = engine_->api();
    return !api->is_maintenance_mode() && !safeCString(api->get_user_id()).empty();
}

std::string QiwoSync::beginUpdate() {
    if (busy()) return "busy";
    if (!updateReady()) return "rime-busy";
    if (composing()) return "composing";
    if (!acquireGuard()) return "busy";
    status_ = "updating";
    error_.clear();
    // If the installer cannot stop the daemon, release this reservation.
    deadline_ = now(CLOCK_MONOTONIC) + 30000000;
    watch();
    return "ready";
}

bool QiwoSync::endUpdate() {
    if (status_ != "updating") return false;
    finish("idle");
    return true;
}

bool QiwoSync::composing() const {
    bool result = false;
    engine_->instance()->inputContextManager().foreach([&](InputContext *ic) {
        auto *state = engine_->state(ic);
        auto id = state ? state->session(false) : 0;
        if (id) {
            RIME_STRUCT(RimeStatus, status);
            if (engine_->api()->get_status(id, &status)) {
                result |= status.is_composing;
                engine_->api()->free_status(&status);
                RIME_STRUCT(RimeContext, context);
                if (engine_->api()->get_context(id, &context)) {
                    result |= context.composition.length > 0 || context.menu.num_candidates > 0;
                    engine_->api()->free_context(&context);
                }
            }
        }
        return !result;
    });
    return result;
}

bool QiwoSync::managed() const {
    std::error_code error;
    auto root = safeCString(engine_->api()->get_user_data_dir());
    if (root.empty()) return true;
    auto path = std::filesystem::path(root) / ".qiwo-sync/managed-v2.json";
    auto status = std::filesystem::symlink_status(path, error);
    return std::filesystem::exists(status) || (error && error != std::errc::no_such_file_or_directory);
}

bool QiwoSync::acquireGuard() {
    try {
        auto root = std::filesystem::path(safeCString(engine_->api()->get_user_data_dir()));
        if (root.empty()) return false;
        auto dir = root / ".qiwo-sync";
        if (std::filesystem::is_symlink(root) || std::filesystem::is_symlink(dir)) return false;
        std::filesystem::create_directories(dir);
        int fd = open((dir / "native-managed.lock").c_str(), O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
        if (fd < 0) return false;
        if (flock(fd, LOCK_EX | LOCK_NB)) { close(fd); return false; }
        guardFd_ = fd;
        return true;
    } catch (...) { return false; }
}

std::string QiwoSync::start(const std::string &requestId) {
    if (busy()) return "busy";
    auto *api = engine_->api();
    if (!requestId.empty() && api->is_maintenance_mode()) return "rime-busy";
    configFile_ = (StandardPaths::global().userDirectory(StandardPathsType::PkgConfig)
                   / "conf/qiwo-webdav.json").string();
    std::error_code fileError;
    if (!std::filesystem::is_regular_file(configFile_, fileError)) {
        finish("failed", "not-configured");
        return "not-configured";
    }
    userDir_ = safeCString(api->get_user_data_dir());
    deviceId_ = safeCString(api->get_user_id());
    if (userDir_.empty() || deviceId_.empty()) return "rime-busy";
    // The shared core uses <user>/sync. Refuse to migrate an active Rime
    // instance's custom external sync directory behind its back.
    auto syncPath = std::filesystem::path(safeCString(api->get_sync_dir()));
    // A fresh installation reports the default as relative "sync" until its
    // first native sync. Rime resolves this against the user data directory.
    if (syncPath.empty()) return "unsupported-sync-directory";
    if (syncPath.is_relative()) syncPath = std::filesystem::path(userDir_) / syncPath;
    if (syncPath.lexically_normal() != (std::filesystem::path(userDir_) / "sync").lexically_normal()) {
        finish("failed", "unsupported-sync-directory");
        return "unsupported-sync-directory";
    }
    if (!requestId.empty() && (requestId.size() != 64 || requestId.find_first_not_of("0123456789abcdef") != std::string::npos)) return "invalid-request";
    if (!acquireGuard()) return "busy";
    managedRequest_ = requestId;
    syncAttempt_ = true;
    cancelled_ = false;
    error_.clear();
    if (requestId.empty() && !beginNative("waiting-export")) { finish("failed", "state-unavailable");return "state-unavailable"; }
    status_ = requestId.empty() ? "checking" : "management";
    if (!spawn(true)) { finish("failed", "helper-unavailable"); return "helper-unavailable"; }
    watch();
    return "started";
}

std::vector<std::string> QiwoSync::companionInfo() const {
    auto *api = engine_->api();
    return {"qiwo-fcitx5-v1", safeCString(api->get_user_data_dir()),
            (StandardPaths::global().userDirectory(StandardPathsType::PkgConfig)
             / "conf/qiwo-webdav.json").string(), safeCString(api->get_user_id()),
            "齐我 Fcitx5 / Rime 5.1.14"};
}

std::string QiwoSync::deploy() {
    if (busy() || !acquireGuard()) return "busy";
    userDir_ = safeCString(engine_->api()->get_user_data_dir());
    if (userDir_.empty()) { finish("failed", "state-unavailable"); return "state-unavailable"; }
    cancelled_ = false;error_.clear();
    if (!beginNative("waiting-deploy")) { finish("failed", "state-unavailable");return "state-unavailable"; }
    status_ = "waiting-deploy";watch();return "started";
}

std::string QiwoSync::changeDeviceId(const std::string &id) {
    if (!validDeviceId(id)) return "invalid-device-id";
    if (busy()) return "busy";
    auto *api = engine_->api();
    if (api->is_maintenance_mode()) return "rime-busy";
    if (composing()) return "composing";
    userDir_ = safeCString(api->get_user_data_dir());
    deviceId_ = safeCString(api->get_user_id());
    if (userDir_.empty() || deviceId_.empty()) return "rime-busy";
    if (id == deviceId_) return "unchanged";
    if (managed()) return "managed-identity-fixed";
    if (!validDeviceId(deviceId_)) return "invalid-current-device-id";
    auto syncPath = std::filesystem::path(safeCString(api->get_sync_dir()));
    if (syncPath.empty()) return "unsupported-sync-directory";
    if (syncPath.is_relative()) syncPath = std::filesystem::path(userDir_) / syncPath;
    if (syncPath.lexically_normal() != (std::filesystem::path(userDir_) / "sync").lexically_normal())
        return "unsupported-sync-directory";
    try {
        if (std::filesystem::exists(std::filesystem::symlink_status(syncPath / id))) return "device-id-in-use";
        if (std::filesystem::is_symlink(syncPath) || std::filesystem::is_symlink(syncPath / deviceId_))
            return "unsupported-sync-directory";
    } catch (...) { return "identity-file-error"; }
    if (!acquireGuard()) return "busy";
    nextDeviceId_ = id;
    identityStarted_ = false;
    cancelled_ = false;
    error_.clear();
    nativeDone_ = nativeFailed_ = false;
    status_ = "changing-device-id";
    watch();
    return "started";
}

void QiwoSync::applyDeviceId() {
    namespace fs = std::filesystem;
    identityStarted_ = true;
    // A user may have started composing between the request and this event.
    if (composing()) { finish("failed", "composing"); return; }
    fs::path root(userDir_), installation = root / "installation.yaml";
    fs::path oldDir = root / "sync" / deviceId_, newDir = root / "sync" / nextDeviceId_;
    fs::path next = root / (".qiwo-installation-next-" + std::to_string(getpid()));
    fs::path backup = root / (".qiwo-installation-backup-" + std::to_string(getpid()));
    bool nextCreated = false, backupCreated = false, stopped = false, moved = false, replaced = false;
    try {
        if (fs::exists(fs::symlink_status(newDir))) throw std::runtime_error("target-exists");
        if (!fs::is_regular_file(fs::symlink_status(installation)) || fs::file_size(installation) > 65536)
            throw std::runtime_error("invalid-installation");
        std::ifstream input(installation);
        std::string original((std::istreambuf_iterator<char>(input)), {});
        if (input.bad()) throw std::runtime_error("read-installation");
        RimeConfig config{};
        auto *api = engine_->api();
        bool loaded = api->config_load_string(&config, original.c_str());
        char savedId[256] = {};
        bool matches = loaded && api->config_get_string(&config, "installation_id", savedId, sizeof(savedId))
                       && deviceId_ == savedId;
        if (loaded) api->config_close(&config);
        if (!matches) throw std::runtime_error("stale-installation");
        std::istringstream lines(original);
        std::string line, changed;
        int count = 0;
        while (std::getline(lines, line)) {
            if (line.rfind("installation_id:", 0) == 0) {
                line = "installation_id: \"" + nextDeviceId_ + "\"";
                ++count;
            }
            changed += line + '\n';
        }
        if (count != 1) throw std::runtime_error("invalid-installation");
        privateFile(next, changed); nextCreated = true;
        privateFile(backup, original); backupCreated = true;
        engine_->releaseAllSession(true);
        api->finalize(); stopped = true;
        fs::create_directories(root / "sync");
        if (fs::exists(oldDir)) { fs::rename(oldDir, newDir); moved = true; }
        fs::rename(next, installation); nextCreated = false; replaced = true;
        engine_->needRefreshAppOption_ = true;
        engine_->rimeStart(true);
        stopped = false;
        std::error_code cleanupError;
        fs::remove(backup, cleanupError); backupCreated = bool(cleanupError);
    } catch (...) {
        std::error_code ignored;
        bool rollbackFailed = false;
        if (replaced) { fs::rename(backup, installation, ignored); rollbackFailed |= bool(ignored); backupCreated = bool(ignored); }
        if (moved) { fs::rename(newDir, oldDir, ignored); rollbackFailed |= bool(ignored); }
        if (nextCreated) fs::remove(next, ignored);
        if (backupCreated && !rollbackFailed) fs::remove(backup, ignored);
        error_ = rollbackFailed ? "device-id-recovery-required" : "device-id-change-failed";
        if (stopped) {
            try { engine_->rimeStart(true); }
            catch (...) { error_ = "device-id-recovery-required"; }
        }
        finish("failed", error_);
    }
}

void QiwoSync::watch() {
    timer_ = engine_->instance()->eventLoop().addTimeEvent(
        CLOCK_MONOTONIC, now(CLOCK_MONOTONIC) + PollInterval, 0,
        [this](EventSourceTime *event, uint64_t) {
            tick();
            if (busy()) { event->setNextInterval(PollInterval); event->setOneShot(); }
            return true;
        });
}

bool QiwoSync::spawn(bool check) {
    std::vector<std::string> args{QIWO_SYNC_PROGRAM, "sync-configured", "--frontend", "fcitx5-rime",
        "--rime-user-dir", userDir_, "--device-id", deviceId_, "--config", configFile_};
    args.emplace_back("--native-managed");
    if (!managedRequest_.empty()) {
        args.emplace_back("--managed-request"); args.push_back(managedRequest_);
    } else if (check) args.emplace_back("--check");
    std::vector<char *> argv;
    for (auto &arg : args) argv.push_back(arg.data());
    argv.push_back(nullptr);
    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions)) return false;
    // Keep the same flock alive in this worker if the host crashes. The parent
    // descriptor is CLOEXEC for all other subprocesses; only this worker gets 198.
    int rc = posix_spawn_file_actions_adddup2(&actions, guardFd_, 198);
    // No shell, credential arguments, inherited stdin, or unbounded output pipe.
    if (!rc) rc = posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    if (!rc) rc = posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0);
    if (!rc) rc = posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0);
    std::string taskEnvironment = "QIWO_NATIVE_TASK_ID=" + nativeId_;
    std::vector<char*> environment;
    for (char **value = environ; *value; ++value) {
        if (std::string_view(*value).substr(0, 20) != "QIWO_NATIVE_TASK_ID=") environment.push_back(*value);
    }
    if (!nativeId_.empty()) environment.push_back(taskEnvironment.data());
    environment.push_back(nullptr);
    if (!rc) rc = posix_spawn(&child_, QIWO_SYNC_PROGRAM, &actions, nullptr, argv.data(), environment.data());
    posix_spawn_file_actions_destroy(&actions);
    if (rc) { child_ = -1; return false; }
    deadline_ = now(CLOCK_MONOTONIC) + NetworkTimeout;
    return true;
}

void QiwoSync::deploymentFinished(const std::string &value) {
    // Rime can signal success just before its maintenance thread clears the
    // busy flag. The upstream notification handler otherwise skips app rules.
    if (value == "success") {
        readinessTimer_ = engine_->instance()->eventLoop().addTimeEvent(
            CLOCK_MONOTONIC, now(CLOCK_MONOTONIC) + PollInterval, 0,
            [this](EventSourceTime *event, uint64_t) {
                if (engine_->api()->is_maintenance_mode()) {
                    event->setNextInterval(PollInterval); event->setOneShot();
                } else { refreshWhenReady(); }
                return true;
            });
    }
    if (status_ != "exporting" && status_ != "merging" && status_ != "deploying" && status_ != "changing-device-id") return;
    if (value == "success" || value == "failure") {
        nativeDone_ = true;
        nativeFailed_ = value == "failure";
    }
}

void QiwoSync::refreshWhenReady() {
    if (!engine_->needRefreshAppOption_ || engine_->api()->is_maintenance_mode()) return;
    if (!engine_->api()->deploy_config_file("fcitx5.yaml", "config_version")) nativeFailed_ = true;
    engine_->updateAppOptions();
    engine_->needRefreshAppOption_ = false;
}

void QiwoSync::native(const std::string &stage) {
    status_ = stage;nativeDone_ = nativeFailed_ = false;
    phase(stage);
    engine_->releaseAllSession(false);
    if (stage == "exporting") {
        engine_->api()->cleanup_all_sessions();
        auto *api = engine_->api();
        exportFuture_ = std::async(std::launch::async, [api] { return qiwo_rime_export_own_snapshots(api) != 0; });
        return;
    }
    if (stage == "deploying") engine_->needRefreshAppOption_ = true;
    bool started = stage == "deploying" ? engine_->api()->start_maintenance(true) : qiwo_rime_start_snapshot_merge(engine_->api());
    if (!started) { acknowledge(false);finish("failed", stage + "-not-started"); }
}

void QiwoSync::reap() {
    int exitStatus = 0;auto result = waitpid(child_, &exitStatus, WNOHANG);
    if (result == 0 || (result < 0 && errno == EINTR)) return;
    child_ = -1;
    if (cancelled_) { finish("cancelled");return; }
    if (status_ == "cancelling") { finish("failed", error_);return; }
    const bool success = result > 0 && WIFEXITED(exitStatus) && WEXITSTATUS(exitStatus) == 0;
    if (status_ == "management") { finish(success ? "succeeded" : "failed", success ? "" : "management-failed");return; }
    if (status_ == "checking") {
        if (!success) { finish("failed", "invalid-settings");return; }
        status_ = "waiting-export";phase(status_);return;
    }
    networkOK_ = success;
    if (control({"sync-state", "--notify-deploy"}).first == 0) {
        if (auto *notifications = engine_->notifications()) notifications->call<INotifications::showTip>(
            "qiwo-pending-deploy", "齐我输入法", "fcitx_rime_deploy", "齐我输入法",
            "配置或词典已更新，请在齐我助手中查看变更并手动部署。", 5000);
    }
    status_ = "waiting-merge";phase(status_);
}

void QiwoSync::tick() {
    if (status_ == "updating") {
        if (now(CLOCK_MONOTONIC) >= deadline_) endUpdate();
        return;
    }
    if (status_ == "changing-device-id" && !identityStarted_) { applyDeviceId(); return; }
    if (child_ > 0) {
        if (now(CLOCK_MONOTONIC) >= deadline_ && status_ != "cancelling") {
            error_ = "network-timeout";
            terminateNetwork();
        } else if (status_ == "cancelling" && now(CLOCK_MONOTONIC) >= deadline_) {
            kill(child_, SIGKILL);
        }
        reap();
        return;
    }
    if (status_ == "waiting-export" || status_ == "waiting-merge" || status_ == "waiting-deploy") {
        if (!quiet()) return;
        if (status_ == "waiting-export") { native("exporting");return; }
        const bool deploy = status_ == "waiting-deploy";
        if (!deploy) {
            int pending = control({"sync-state", "--pending", "merge"}).first;
            if (pending == 10) { finish(networkOK_ ? "succeeded" : "failed", networkOK_ ? "" : "network-failed");return; }
            if (pending != 0) { finish("failed", "state-unavailable");return; }
        }
        auto token = control({"apply-state", "--kind", deploy ? "deploy" : "merge"});
        if (token.first || token.second.size() != 64) { finish("failed", "state-unavailable");return; }
        applyToken_ = token.second;
        native(deploy ? "deploying" : "merging");return;
    }
    if (status_ == "exporting" && exportFuture_.valid()) {
        if (exportFuture_.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return;
        nativeFailed_ = !exportFuture_.get();nativeDone_ = true;
    }
    if (!nativeDone_ || engine_->api()->is_maintenance_mode()) return;
    refreshWhenReady();
    if (status_ == "changing-device-id") {
        if (!error_.empty()) { finish("failed", error_); return; }
        if (nativeFailed_ || nextDeviceId_ != safeCString(engine_->api()->get_user_id())) {
            finish("failed", "device-id-deploy-failed"); return;
        }
        finish("succeeded");
        return;
    }
    const bool nativeOK = !nativeFailed_;
    const bool recorded = acknowledge(nativeOK);
    if (cancelled_) { finish("cancelled");return; }
    if (!nativeOK || !recorded) { finish("failed", status_ + "-failed");return; }
    if (status_ == "exporting") {
        status_ = "network";
        if (!phase(status_) || !spawn(false)) finish("failed", "helper-unavailable");
    } else if (status_ == "merging" || status_ == "deploying") {
        finish(networkOK_ ? "succeeded" : "failed", networkOK_ ? "" : "network-failed");
    }
}

bool QiwoSync::cancelManaged(const std::string &id) {
    return !id.empty() && managedRequest_ == id && busy() && cancel();
}

void QiwoSync::terminateNetwork() {
    if (status_ == "cancelling") return;
    status_ = "cancelling";
    kill(child_, SIGTERM);
    deadline_ = now(CLOCK_MONOTONIC) + TermGrace;
}

bool QiwoSync::cancel() {
    if (status_ == "changing-device-id" || status_ == "updating") return false;
    if (!busy()) return false;
    cancelled_ = true;
    if (child_ > 0) terminateNetwork();
    else if (status_ == "waiting-for-idle" || status_ == "waiting-export" || status_ == "waiting-merge" || status_ == "waiting-deploy") { acknowledge(false);finish("cancelled"); }
    // Native Rime maintenance cannot safely be interrupted; tick waits for it.
    return true;
}

void QiwoSync::finish(const std::string &status, const std::string &error) {
    if (syncAttempt_) {
        autoSyncSchedule_.completed(now(CLOCK_MONOTONIC));
        syncAttempt_ = false;
    }
    if (!nativeId_.empty()) {
        phase(status == "succeeded" ? "succeeded" : status == "cancelled" ? "cancelled" : "failed");
        nativeId_.clear();
    }
    status_ = status;
    error_ = error;
    managedRequest_.clear();
    if (guardFd_ >= 0) { close(guardFd_); guardFd_ = -1; }
}
}
