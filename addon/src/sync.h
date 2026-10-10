// SPDX-License-Identifier: LGPL-2.1-or-later
#pragma once
#include <fcitx-utils/event.h>
#include <memory>
#include <string>
#include <vector>
#include <sys/types.h>
#include "auto_sync.h"

namespace fcitx::rime {
class RimeEngine;

// All Rime API calls and state transitions stay on the Fcitx event thread.
// Only the network leg runs in a child process, polled without blocking.
class QiwoSync {
public:
    explicit QiwoSync(RimeEngine *engine);
    ~QiwoSync();
    std::string start(const std::string &requestId = "");
    bool managed() const;
    std::string deploy();
    std::string changeDeviceId(const std::string &id);
    std::vector<std::string> companionInfo() const;
    bool cancel();
    bool cancelManaged(const std::string &id);
    bool busy() const;
    std::string beginUpdate();
    bool endUpdate();
    bool updateReady() const;
    const std::string &status() const { return status_; }
    const std::string &error() const { return error_; }
    void deploymentFinished(const std::string &value);
private:
    bool composing() const;
    bool acquireGuard();
    int guardFd_ = -1;
    std::string managedRequest_;
    void watch();
    bool spawn(bool check);
    void native(const std::string &stage);
    void tick();
    void finish(const std::string &status, const std::string &error = "");
    void reap();
    void applyDeviceId();
    void refreshWhenReady();
    unsigned autoSyncMinutes() const;
    void autoSyncTick();
    RimeEngine *engine_;
    std::unique_ptr<EventSourceTime> timer_;
    std::unique_ptr<EventSourceTime> readinessTimer_;
    std::unique_ptr<EventSourceTime> autoSyncTimer_;
    AutoSyncSchedule autoSyncSchedule_;
    bool syncAttempt_ = false;
    std::string status_ = "idle", error_;
    std::string userDir_, configFile_, deviceId_;
    std::string nextDeviceId_;
    bool identityStarted_ = false;
    pid_t child_ = -1;
    uint64_t deadline_ = 0;
    bool nativeDone_ = false, nativeFailed_ = false, cancelled_ = false;
};
}
