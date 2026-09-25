// SPDX-License-Identifier: LGPL-2.1-or-later
#pragma once
#include <fcitx/inputcontext.h>
#include <fcitx/surroundingtext.h>
#include <string>
#include <deque>

namespace fcitx::rime {
std::string formatCommit(InputContext &ic, const std::string &text, bool enabled,
                         const SurroundingText *context = nullptr);

// Some editors expose their inline preedit as part of surrounding text. Keep
// the original replacement range so formatting never treats that as a neighbor.
class SpacingContext {
public:
    void capture(InputContext &ic);
    void observePreedit(InputContext &ic);
    void reset() { before_.invalidate(); preedits_.clear(); }
    std::string commit(InputContext &ic, const std::string &text, bool enabled);
private:
    SurroundingText before_;
    std::deque<std::string> preedits_;
};
}
