// SPDX-License-Identifier: GPL-2.0-or-later
// Temporary, version-pinned v1 forwarding for the dedicated validation session.
#include <plugin.h>
#include <wayland_server.h>
#include <wayland/seat.h>
#include <wayland/textinput_v1.h>
#include <wayland/inputmethod_v1.h>
#include <QDebug>

class Forwarder final : public KWin::Plugin {
public:
    Forwarder() {
        auto *text = KWin::waylandServer()->seat()->textInputV1();
        connect(text, &KWin::TextInputV1Interface::surroundingTextChanged, this, [text] {
            auto *context = KWin::waylandServer()->inputMethod()->context();
            if (context && text->isEnabled()) {
                context->sendSurroundingText(text->surroundingText(),
                    text->surroundingTextCursorPosition(), text->surroundingTextSelectionAnchor());
            }
        });
        qWarning("QIWO_SESSION_V1_FORWARDER_LOADED");
    }
};

class Factory final : public KWin::PluginFactory {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID PluginFactory_iid FILE "metadata.json")
    Q_INTERFACES(KWin::PluginFactory)
public:
    std::unique_ptr<KWin::Plugin> create() const override {
        // Even if accidentally discovered by another KWin, remain inactive.
        if (qgetenv("QIWO_WAYLAND_SESSION") != "1" ||
            qgetenv("XDG_CONFIG_HOME") != QByteArray(QIWO_SESSION_CONFIG)) return nullptr;
        return std::make_unique<Forwarder>();
    }
};
#include "context.moc"
