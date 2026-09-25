// Reuse the minimal frontend and assertions, but run independent spacing cases.
#define main prototype_main
#include "../../prototype/tests/input_smoke.cpp"
#undef main
#include "spacing.h"
#include <fcitx/surroundingtext.h>
#include <fcitx/action.h>
#include <fcitx/userinterfacemanager.h>

class DbusClient : public Client {
public:
    using Client::Client;
    const char *frontend() const override { return "dbus"; }
};

class WaylandClient : public Client {
public:
    using Client::Client;
    const char *frontend() const override { return "wayland"; }
};

void context(Client &client, const std::string &text, unsigned cursor, unsigned anchor) {
    client.committed.clear();
    client.setCapabilityFlags(fcitx::CapabilityFlags{fcitx::CapabilityFlag::Preedit, fcitx::CapabilityFlag::SurroundingText});
    client.surroundingText().setText(text, cursor, anchor);
}

void chinese(Client &client, bool click = false) {
    for (char c : std::string("nihao")) client.press(std::string(1, c));
    require(client.committed.empty(), "composition committed prematurely");
    if (click) {
        auto candidates = client.inputPanel().candidateList();
        require(candidates && candidates->size(), "no clickable candidate");
        candidates->candidate(0).select(&client);
    } else client.press("space");
}

void toggleAscii(Client &client) {
    client.press("Shift_L");
    fcitx::KeyEvent release(&client, fcitx::Key("Shift_L"), true);
    client.keyEvent(release);
}

int main(int argc, char **argv) {
    fcitx::Instance instance(argc, argv);
    instance.addonManager().registerDefaultLoader(nullptr);
    std::unique_ptr<Client> client;
    std::unique_ptr<fcitx::EventSourceTime> poll;
    int result = 1;
    unsigned ticks = 0;
    instance.eventDispatcher().schedule([&] {
        client = std::make_unique<Client>(instance, "qiwo-prototype-editor");
        client->focusIn();
        instance.setCurrentInputMethod(client.get(), "rime", false);
        poll = instance.eventLoop().addTimeEvent(CLOCK_MONOTONIC, fcitx::now(CLOCK_MONOTONIC) + 100000, 0,
            [&](fcitx::EventSourceTime *event, uint64_t) {
                if (rime_get_api()->is_maintenance_mode() && ++ticks < 2400) {
                    event->setNextInterval(100000); event->setOneShot(); return true;
                }
                try {
                    require(!rime_get_api()->is_maintenance_mode(), "deployment timeout");
                    auto &c = *client;
                    // First key causes the session/schema actions to be initialized.
                    c.press("n"); c.press("Escape");
                    auto *toggle = instance.userInterfaceManager().lookupAction("fcitx-rime-rime_frost-auto_commit_spacing");
                    require(toggle, "spacing schema action missing");
                    bool restored = std::getenv("QIWO_EXPECT_SAVED_SPACING");
                    context(c, "abc", 3, 3); chinese(c);
                    std::cout << "initial spacing action=" << toggle->shortText(&c) << ", commit=[" << c.committed << "]\n";
                    require(c.committed == (restored ? " 你好" : "你好"), "default off / restart restore failed");
                    if (!restored) toggle->activate(&c);
                    context(c, "abc", 3, 3); chinese(c);
                    require(c.committed == " 你好", "left boundary Chinese commit");
                    context(c, "abc", 0, 0); chinese(c, true);
                    require(c.committed == "你好 ", "right boundary mouse selection");
                    context(c, "A旧词B", 3, 1); chinese(c);
                    require(c.committed == " 你好 ", "selected text replacement boundaries");
                    context(c, "abc ", 4, 4); chinese(c);
                    require(c.committed == "你好", "duplicate whitespace");
                    context(c, "abc\n", 4, 4); chinese(c);
                    require(c.committed == "你好", "crossed newline");
                    // KTextEditor embeds the inline preedit in its surrounding
                    // text; normal Qt/GTK fields do not. Distinguish the two
                    // using the original replacement range, not the app name.
                    fcitx::rime::SpacingContext tracked;
                    c.surroundingText().invalidate(); tracked.capture(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni hao"));
                    c.surroundingText().setText("ni hao", 0, 0);
                    require(tracked.commit(c, "你好", true) == "你好", "missing initial Qt context used embedded preedit");
                    context(c, "", 0, 0); tracked.capture(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni hao"));
                    c.surroundingText().setText("ni hao", 0, 0);
                    require(tracked.commit(c, "你好", true) == "你好", "embedded preedit added trailing space");
                    // A following composition can start in the same Rime event.
                    c.inputPanel().setClientPreedit(fcitx::Text("shi jie"));
                    c.surroundingText().setText("你好shi jie", 2, 2);
                    require(tracked.commit(c, "世界", true) == "世界", "snapshot did not advance after commit");
                    context(c, "ni hao", 0, 0); tracked.capture(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni hao"));
                    require(tracked.commit(c, "你好", true) == "你好 ", "literal neighbor mistaken for preedit");
                    context(c, "𠀀旧B", 2, 1); tracked.capture(c);
                    c.surroundingText().setText("𠀀ni haoB", 3, 3);
                    require(tracked.commit(c, "你好", true) == "你好 ", "embedded preedit selection / Unicode boundaries");
                    // Unrelated document edits invalidate exact reconstruction;
                    // the latest supplied context must win over the snapshot.
                    context(c, "A", 1, 1); tracked.capture(c);
                    c.surroundingText().setText("中文", 2, 2);
                    require(tracked.commit(c, "你好", true) == "你好", "stale composition snapshot reused");
                    // The Wayland client may still echo the preceding preedit
                    // at commit time (observed during whole-field replacement).
                    context(c, "你好 abc", 0, 6); tracked.capture(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni ha"));
                    tracked.observePreedit(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni hao"));
                    c.surroundingText().setText("ni ha", 0, 0);
                    require(tracked.commit(c, "你好", true) == "你好", "delayed preedit became a right neighbor");
                    // History must not escape the composition it came from.
                    context(c, "", 0, 0); tracked.capture(c);
                    c.surroundingText().setText("ni ha", 0, 0);
                    require(tracked.commit(c, "你好", true) == "你好 ", "previous composition preedit reused");
                    context(c, "A旧B", 1, 2); tracked.capture(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni ha"));
                    tracked.observePreedit(c);
                    c.inputPanel().setClientPreedit(fcitx::Text("ni hao"));
                    c.surroundingText().setText("Ani haB", 1, 1);
                    require(tracked.commit(c, "你好", true) == " 你好 ", "delayed preedit lost literal neighbors");
                    c.inputPanel().setClientPreedit(fcitx::Text());
                    tracked.reset();
                    // Exercise the bridge with a supplementary-plane code point.
                    context(c, "𠀀旧B", 1, 2);
                    require(fcitx::rime::formatCommit(c, "A", true) == " A", "UTF-8 selection offsets");
                    c.surroundingText().invalidate();
                    require(fcitx::rime::formatCommit(c, "中文ABC", true) == "中文 ABC", "missing context internal spacing");
                    require(fcitx::rime::formatCommit(c, "中文ABC", false) == "中文ABC", "disabled mixed commit");
                    context(c, "中文", 2, 2);
                    c.setCapabilityFlags(fcitx::CapabilityFlag::Preedit);
                    require(fcitx::rime::formatCommit(c, "A", true) == "A", "used unavailable context");
                    for (auto flag : {fcitx::CapabilityFlag::Password, fcitx::CapabilityFlag::Sensitive}) {
                        c.setCapabilityFlags(fcitx::CapabilityFlags{fcitx::CapabilityFlag::SurroundingText, flag});
                        require(fcitx::rime::formatCommit(c, "中文ABC", true) == "中文ABC", "sensitive field formatting");
                    }
                    context(c, "中文", 2, 2);
                    toggleAscii(c);
                    c.press("a");
                    require(c.committed == " a", "ASCII direct path / duplicate commit");
                    context(c, "中文 a", 4, 4); c.press("b");
                    require(c.committed == "b", "ordinary ASCII fallback changed");
                    context(c, "中文", 2, 2);
                    c.press("Control+a"); c.press("Alt+a"); c.press("Super+a");
                    fcitx::KeyEvent release(&c, fcitx::Key("a"), true);
                    c.keyEvent(release);
                    require(c.committed.empty(), "shortcut or release committed text");
                    toggleAscii(c);
                    {
                        // Reproduce valid-but-stale GTK text after Firefox
                        // clears/selects a field. Both commit paths must ignore
                        // its boundaries, while internal formatting still works.
                        DbusClient firefox(instance, "firefox");
                        context(firefox, "你好 abc", 0, 0);
                        require(fcitx::rime::formatCommit(firefox, "a", true) == "a", "Firefox stale right boundary used");
                        context(firefox, "abc", 3, 3);
                        fcitx::rime::SpacingContext browserContext;
                        browserContext.capture(firefox);
                        require(browserContext.commit(firefox, "你好", true) == "你好", "Firefox stale left boundary used");
                        require(browserContext.commit(firefox, "中文ABC", true) == "中文 ABC", "Firefox internal spacing disabled");
                        require(browserContext.commit(firefox, "中文ABC", false) == "中文ABC", "Firefox spacing toggle ignored");
                        firefox.setCapabilityFlags(fcitx::CapabilityFlag::Password);
                        require(browserContext.commit(firefox, "中文ABC", true) == "中文ABC", "Firefox password formatting");
                        DbusClient kate(instance, "kate");
                        context(kate, "abc", 3, 3);
                        require(fcitx::rime::formatCommit(kate, "你好", true) == " 你好", "GTK restriction affected Qt");
                        WaylandClient nativeFirefox(instance, "firefox");
                        context(nativeFirefox, "abc", 3, 3);
                        require(fcitx::rime::formatCommit(nativeFirefox, "你好", true) == " 你好", "GTK restriction affected native Wayland");
                    }
                    toggle->activate(&c);
                    context(c, "abc", 3, 3); chinese(c);
                    require(c.committed == "你好", "disable did not restore original behavior");
                    toggle->activate(&c); // Persist enabled for the next process.
                    std::cout << "PASS: spacing commits, candidate clicks, selections, UTF-8, fallback, shortcuts, default/restore\n";
                    result = 0;
                } catch (const std::exception &error) { std::cerr << "FAIL: " << error.what() << '\n'; }
                client.reset(); instance.exit(); return false;
            });
    });
    instance.exec();
    return result;
}
