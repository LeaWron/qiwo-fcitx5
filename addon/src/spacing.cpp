// SPDX-License-Identifier: LGPL-2.1-or-later
#include "spacing.h"
#include <fcitx/surroundingtext.h>
#include <fcitx/inputpanel.h>
#include <fcitx-utils/utf8.h>
#include <qiwo_input_format.h>
#include <algorithm>
#include <memory>

namespace fcitx::rime {
namespace {
bool usableSurroundingText(const InputContext &ic) {
    // Firefox's GTK path can report the previous document/selection as valid
    // after an edit. GTK3 also loses Firefox's selection anchor. Do not guess
    // either from key history. Native Wayland is a separate protocol and is
    // deliberately not covered by this DBus/GTK compatibility restriction.
    return ic.capabilityFlags().test(CapabilityFlag::SurroundingText) &&
           !ic.capabilityFlags().testAny(CapabilityFlag::PasswordOrSensitive) &&
           !(ic.program() == "firefox" && ic.frontendName() == "dbus");
}

bool boundaries(const SurroundingText &context, std::string &left, std::string &right) {
    if (!context.isValid()) return false;
    const auto &value = context.text();
    const auto length = utf8::lengthValidated(value);
    const auto start = std::min(context.cursor(), context.anchor());
    const auto end = std::max(context.cursor(), context.anchor());
    if (length == utf8::INVALID_LENGTH || end > length) return false;
    auto startIt = value.begin(), endIt = value.begin();
    for (unsigned i = 0; i < start; ++i) startIt = utf8::nextChar(startIt);
    for (unsigned i = 0; i < end; ++i) endIt = utf8::nextChar(endIt);
    left.assign(value.begin(), startIt);
    right.assign(endIt, value.end());
    return true;
}
}

std::string formatCommit(InputContext &ic, const std::string &text, bool enabled,
                         const SurroundingText *context) {
    if (!enabled || ic.capabilityFlags().testAny(CapabilityFlag::PasswordOrSensitive)) {
        return text;
    }
    std::string before, after;
    const char *left = nullptr, *right = nullptr;
    const auto &surrounding = context ? *context : ic.surroundingText();
    if (usableSurroundingText(ic) && boundaries(surrounding, before, after)) {
        left = before.c_str();
        right = after.c_str();
    }
    std::unique_ptr<char, decltype(&qiwo_input_format_free_string)> formatted(
        qiwo_input_format_commit_text(text.c_str(), left, right, {true}),
        qiwo_input_format_free_string);
    return formatted ? std::string(formatted.get()) : text;
}

void SpacingContext::capture(InputContext &ic) {
    preedits_.clear();
    if (usableSurroundingText(ic)) before_ = ic.surroundingText();
    else reset();
}

void SpacingContext::observePreedit(InputContext &ic) {
    if (usableSurroundingText(ic)) {
        const auto preedit = ic.inputPanel().clientPreedit().toString();
        if (!preedit.empty() && (preedits_.empty() || preedits_.back() != preedit)) {
            // Wayland clients can still report an earlier preedit when the
            // next key arrives. Record only preedits we actually emitted in
            // this composition, never infer them from document text.
            if (preedits_.size() == 64) preedits_.pop_front();
            preedits_.push_back(preedit);
        }
    } else reset();
}

std::string SpacingContext::commit(InputContext &ic, const std::string &text, bool enabled) {
    auto context = ic.surroundingText();
    std::string left, right;
    const auto preedit = ic.inputPanel().clientPreedit().toString();
    if (!preedit.empty() && !before_.isValid()) {
        // Qt may omit the initial empty surrounding-text update. Without a
        // starting snapshot we cannot distinguish preedit from real neighbors.
        context.invalidate();
    } else if (!preedit.empty() && context.isValid() && boundaries(before_, left, right)) {
        const auto start = std::min(before_.cursor(), before_.anchor());
        // Exact reconstruction distinguishes embedded preedit from identical
        // literal neighbors, including a delayed client echo of an older
        // preedit from this same composition.
        auto embedded = [&](const std::string &candidate) {
            if (left.size() + candidate.size() + right.size() != context.text().size()) return false;
            const auto count = utf8::lengthValidated(candidate);
            return count != utf8::INVALID_LENGTH && context.text() == left + candidate + right &&
                context.cursor() >= start && context.cursor() <= start + count &&
                context.anchor() >= start && context.anchor() <= start + count;
        };
        if (embedded(preedit) || std::any_of(preedits_.begin(), preedits_.end(), embedded)) {
            context = before_;
        }
    }
    preedits_.clear();
    auto result = formatCommit(ic, text, enabled, &context);
    // Rime can commit and begin the next composition in the same key event.
    // Advance the snapshot without waiting for asynchronous client feedback.
    const auto count = utf8::lengthValidated(result);
    if (usableSurroundingText(ic) &&
        count != utf8::INVALID_LENGTH && boundaries(context, left, right)) {
        auto cursor = std::min(context.cursor(), context.anchor()) + count;
        before_.setText(left + result + right, cursor, cursor);
    } else reset();
    return result;
}
}
