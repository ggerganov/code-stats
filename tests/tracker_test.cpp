#include "issue_tracker/tracker.h"

#include <filesystem>
#include <iostream>
#include <stdexcept>

namespace {

void expect(bool condition, const char * message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

}

int main() {
    const std::filesystem::path database = std::filesystem::current_path() / "tracker-test-issues.db";
    try {
        std::filesystem::remove(database);
        issue_tracker::Tracker tracker(database);
        expect(tracker.list_issues().empty(), "new tracker must be empty");
        const uint64_t first = tracker.add_issue("First issue", "First description");
        const uint64_t second = tracker.add_issue("Second issue", "");
        expect(first == 1 && second == 2, "issue IDs must be sequential");
        tracker.save();

        issue_tracker::Tracker loaded(database);
        expect(loaded.list_issues().size() == 2, "saved issues must be loaded");
        expect(loaded.get_issue(first).title == "First issue", "title must round-trip");
        expect(loaded.get_issue(first).description == "First description", "description must round-trip");
        loaded.close_issue(first);
        loaded.save();

        issue_tracker::Tracker closed(database);
        expect(closed.get_issue(first).status == issue_tracker::IssueStatus::closed, "close must persist");
        expect(closed.get_issue(second).status == issue_tracker::IssueStatus::open, "other issues must stay open");
        bool missing = false;
        try {
            closed.get_issue(99);
        } catch (const std::out_of_range &) {
            missing = true;
        }
        expect(missing, "missing issue must throw");
        std::filesystem::remove(database);
    } catch (const std::exception & error) {
        std::filesystem::remove(database);
        std::cerr << error.what() << '\n';
        return 1;
    }
    std::cout << "tracker tests passed\n";
    return 0;
}
