// Exercise the real dynamically loaded addon and real Qiwo data through Fcitx.
#include <fcitx/addonmanager.h>
#include <fcitx/candidatelist.h>
#include <fcitx/inputcontext.h>
#include <fcitx/inputpanel.h>
#include <fcitx/focusgroup.h>
#include <fcitx/instance.h>
#include <fcitx-utils/event.h>
#include <fcitx-utils/eventdispatcher.h>
#include <rime_api.h>
#include <iostream>
#include <cstdlib>
#include <memory>
#include <stdexcept>

class Client : public fcitx::InputContext {
public:
    Client(fcitx::Instance &instance, const std::string &program)
        : InputContext(instance.inputContextManager(), program) {
        setCapabilityFlags(fcitx::CapabilityFlag::Preedit);
        created();
    }
    ~Client() override { destroy(); }
    const char *frontend() const override { return "qiwo-prototype"; }
    std::string committed;
    void press(const std::string &key) {
        fcitx::KeyEvent event(this, fcitx::Key(key), false);
        keyEvent(event);
        // Simulate an ordinary text widget's fallback for unhandled characters.
        if (!event.accepted() && key.size() == 1) committed += key;
    }
protected:
    void commitStringImpl(const std::string &text) override { committed += text; }
    void deleteSurroundingTextImpl(int, unsigned int) override {}
    void forwardKeyImpl(const fcitx::ForwardKeyEvent &) override {}
    void updatePreeditImpl() override {}
};

void require(bool value, const char *message) {
    if (!value) throw std::runtime_error(message);
}

int main(int argc, char **argv) {
    fcitx::Instance instance(argc, argv);
    instance.addonManager().registerDefaultLoader(nullptr);
    int result = 1;
    std::unique_ptr<fcitx::FocusGroup> focus;
    std::unique_ptr<Client> editor;
    std::unique_ptr<fcitx::EventSourceTime> poll;
    unsigned ticks = 0;
    bool capturePending = false;
    instance.eventDispatcher().schedule([&] {
        editor = std::make_unique<Client>(instance, "qiwo-prototype-editor");
        if (const char *display = std::getenv("QIWO_VISUAL_DISPLAY")) {
            focus = std::make_unique<fcitx::FocusGroup>(std::string("x11:") + display, instance.inputContextManager());
            editor->setFocusGroup(focus.get());
            editor->setCursorRect(fcitx::Rect(80, 100, 2, 24));
        }
        editor->focusIn();
        instance.setCurrentInputMethod(editor.get(), "rime", false);
        poll = instance.eventLoop().addTimeEvent(CLOCK_MONOTONIC, fcitx::now(CLOCK_MONOTONIC) + 100000, 0,
            [&](fcitx::EventSourceTime *event, uint64_t) {
                if (rime_get_api()->is_maintenance_mode() && ++ticks < 2400) {
                    event->setNextInterval(100000);
                    event->setOneShot();
                    return true;
                }
                try {
                    require(!rime_get_api()->is_maintenance_mode(), "deployment timed out");
                    require(instance.inputMethod(editor.get()) == "rime", "Rime not active");
                    if (!capturePending) {
                    for (char c : std::string("nihao")) editor->press(std::string(1, c));
                    const auto preedit = editor->inputPanel().clientPreedit().toString();
                    std::cout << "preedit=" << preedit << '\n';
                    require(preedit.find("ni") != std::string::npos, "composition preedit missing");
                    auto list = editor->inputPanel().candidateList();
                    require(list && list->size() > 0, "no candidates");
                    std::cout << "candidate[0]=" << list->candidate(0).text().toString() << '\n';
                    if (std::getenv("QIWO_VISUAL_DISPLAY")) {
                        capturePending = true;
                        std::cout << "CANDIDATE_READY" << std::endl;
                        event->setNextInterval(2000000);
                        event->setOneShot();
                        return true;
                    }
                    }
                    editor->press("space");
                    std::cout << "committed=" << editor->committed << '\n';
                    require(editor->committed == "你好", "unexpected Chinese commit");
                    editor->committed.clear();
                    for (char c : std::string("nihao")) editor->press(std::string(1, c));
                    const auto beforeDelete = editor->inputPanel().clientPreedit().toString();
                    editor->press("BackSpace");
                    require(editor->inputPanel().clientPreedit().toString().size() < beforeDelete.size(),
                            "BackSpace did not remove a composition letter");
                    editor->press("o");
                    editor->press("Return");
                    require(editor->committed == "nihao", "Return did not commit raw letters");
                    editor->committed.clear();
                    for (char c : std::string("nihao")) editor->press(std::string(1, c));
                    auto alternatives = editor->inputPanel().candidateList();
                    require(alternatives && alternatives->size() >= 2, "second candidate unavailable");
                    const auto second = alternatives->candidate(1).text().toString();
                    editor->press("2");
                    require(editor->committed == second, "number key did not select second candidate");
                    editor->focusOut();
                    Client terminal(instance, "qiwo-prototype-terminal");
                    terminal.focusIn();
                    instance.setCurrentInputMethod(&terminal, "rime", false);
                    require(instance.inputMethod(&terminal) == "rime", "terminal Rime not active");
                    terminal.press("n");
                    require(terminal.inputPanel().clientPreedit().empty(), "app_options ascii_mode not applied");
                    require(terminal.committed == "n", "terminal did not receive ASCII input");
                    terminal.focusOut();
                    editor->focusIn();
                    editor->press("n");
                    require(!editor->inputPanel().clientPreedit().empty(), "per-program Chinese state lost");
                    editor->press("Escape");
                    std::cout << "PASS: addon load, Qiwo deployment, Chinese commit, composition, BackSpace, Return, number selection, app_options, Program state\n";
                    result = 0;
                } catch (const std::exception &error) {
                    std::cerr << "FAIL: " << error.what() << '\n';
                }
                editor.reset();
                instance.exit();
                return false;
            });
    });
    instance.exec();
    editor.reset();
    return result;
}
