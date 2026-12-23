#include "issue_tracker/exporter.h"
#include "issue_tracker/summary.h"
#include "issue_tracker/tracker.h"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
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
        expect(closed.get_issue(second).priority == issue_tracker::IssuePriority::medium, "default priority must be medium");
        closed.set_priority(second, issue_tracker::IssuePriority::high);
        closed.save();
        issue_tracker::Tracker prioritized(database);
        expect(prioritized.get_issue(second).priority == issue_tracker::IssuePriority::high, "priority must persist");
        expect(prioritized.search_issues("first").size() == 1, "title search must match");
        expect(prioritized.search_issues("DESCRIPTION").size() == 1, "description search must ignore case");
        expect(prioritized.search_issues("SECOND").size() == 1, "title search must ignore case");
        expect(prioritized.search_issues("missing").empty(), "missing search must return no issues");
        expect(prioritized.search_issues("").empty(), "empty search must return no issues");
        const issue_tracker::IssueSummary summary = issue_tracker::make_summary(prioritized.list_issues());
        expect(summary.open == 1 && summary.closed == 1, "summary must count statuses");
        expect(summary.low == 0 && summary.medium == 1 && summary.high == 1, "summary must count priorities");
        std::ostringstream summary_output;
        issue_tracker::print_summary(summary, summary_output);
        expect(summary_output.str().find("medium: 1") != std::string::npos, "summary must format medium priority");
        expect(summary_output.str().find("high: 1") != std::string::npos, "summary must format high priority");
        const std::filesystem::path export_path = std::filesystem::current_path() / "tracker-test-export.txt";
        issue_tracker::export_issues(prioritized.list_issues(), export_path);
        {
            std::ifstream exported(export_path);
            std::string line;
            std::getline(exported, line);
            expect(line == "#1 [closed] [medium] First issue", "export must include status and priority");
            std::getline(exported, line);
            expect(line == "First description", "export must include descriptions");
        }
        std::filesystem::remove(export_path);
        bool missing = false;
        try {
            prioritized.get_issue(99);
        } catch (const std::out_of_range &) {
            missing = true;
        }
        expect(missing, "missing issue must throw");
        const std::filesystem::path legacy_database = std::filesystem::current_path() / "tracker-test-legacy.db";
        {
            std::ofstream legacy(legacy_database);
            legacy << "1 open \"Legacy issue\" \"Legacy description\"\n";
        }
        issue_tracker::Tracker legacy(legacy_database);
        expect(legacy.get_issue(1).priority == issue_tracker::IssuePriority::medium, "legacy issues must default to medium");
        prioritized.reopen_issue(first);
        expect(prioritized.get_issue(first).status == issue_tracker::IssueStatus::open, "reopen must update status");
        prioritized.save();
        issue_tracker::Tracker reopened(database);
        expect(reopened.get_issue(first).status == issue_tracker::IssueStatus::open, "reopen must persist");
        std::filesystem::remove(legacy_database);
        std::filesystem::remove(database);
    } catch (const std::exception & error) {
        std::filesystem::remove(database);
        std::filesystem::remove(std::filesystem::current_path() / "tracker-test-legacy.db");
        std::filesystem::remove(std::filesystem::current_path() / "tracker-test-export.txt");
        std::cerr << error.what() << '\n';
        return 1;
    }
    std::cout << "tracker tests passed\n";
    return 0;
}
