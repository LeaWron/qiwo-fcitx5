// SPDX-License-Identifier: GPL-2.0-or-later
// Diagnostic equivalent of kwin-v1-surrounding.patch. Never install globally.
#include <plugin.h>
#include <wayland_server.h>
#include <wayland/seat.h>
#include <wayland/textinput_v1.h>
#include <wayland/inputmethod_v1.h>
#include <QDebug>

class ContextForwarder final : public KWin::Plugin {
public:
    ContextForwarder() {
        auto *text = KWin::waylandServer()->seat()->textInputV1();
        connect(text, &KWin::TextInputV1Interface::surroundingTextChanged,
                this, [text] {
            auto *context = KWin::waylandServer()->inputMethod()->context();
            if (context && text->isEnabled()) {
                context->sendSurroundingText(text->surroundingText(),
                    text->surroundingTextCursorPosition(),
                    text->surroundingTextSelectionAnchor());
            }
        });
        qWarning("QIWO_TEST_V1_CONTEXT_FORWARDER_LOADED");
    }
};

class ContextFactory final : public KWin::PluginFactory {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID PluginFactory_iid FILE "metadata.json")
    Q_INTERFACES(KWin::PluginFactory)
public:
    std::unique_ptr<KWin::Plugin> create() const override {
        if (qgetenv("QIWO_NATIVE_TEST_CHILD") != "1" ||
            qgetenv("QIWO_WAYLAND_KWIN_V1_FIX") != "1" ||
            !qgetenv("XDG_CONFIG_HOME").endsWith("/wayland-autotest/config")) {
            return nullptr;
        }
        return std::make_unique<ContextForwarder>();
    }
};

#include "kwin_v1_context.moc"
