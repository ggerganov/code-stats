#include "issue_tracker/exporter.h"
#include "issue_tracker/summary.h"
#include "issue_tracker/tracker.h"

#include <iostream>
#include <string>
#include <vector>

namespace {

void usage(std::ostream & output) {
    output << "usage: issue-tracker [--db PATH] <command>\n"
           << "  add <title> [description]\n"
           << "  list\n"
           << "  search <query>\n"
           << "  export <path>\n"
           << "  summary\n"
           << "  show <id>\n"
           << "  close <id>\n"
           << "  reopen <id>\n"
           << "  priority <id> <low|medium|high>\n";
}

void print_issue(const issue_tracker::Issue & issue) {
    std::cout << '#' << issue.id << " [" << issue_tracker::to_string(issue.status)
              << "] [" << issue_tracker::to_string(issue.priority)
              << "] " << issue.title << '\n';
}

}

int main(int argc, char ** argv) {
    std::vector<std::string> args(argv + 1, argv + argc);
    std::filesystem::path database = "issues.db";
    if (args.size() >= 2 && args[0] == "--db") {
        database = args[1];
        args.erase(args.begin(), args.begin() + 2);
    }
    if (args.empty()) {
        usage(std::cerr);
        return 2;
    }
    try {
        issue_tracker::Tracker tracker(database);
        const std::string & command = args[0];
        if (command == "add" && (args.size() == 2 || args.size() == 3)) {
            const std::string description = args.size() == 3 ? args[2] : "";
            const uint64_t id = tracker.add_issue(args[1], description);
            tracker.save();
            std::cout << "created issue #" << id << ": " << args[1] << '\n';
        } else if (command == "list" && args.size() == 1) {
            for (const issue_tracker::Issue & issue : tracker.list_issues()) {
                print_issue(issue);
            }
        } else if (command == "search" && args.size() == 2) {
            for (const issue_tracker::Issue & issue : tracker.search_issues(args[1])) {
                print_issue(issue);
            }
        } else if (command == "export" && args.size() == 2) {
            const std::vector<issue_tracker::Issue> issues = tracker.list_issues();
            issue_tracker::export_issues(issues, args[1]);
            std::cout << "exported " << issues.size() << " issues to " << args[1] << '\n';
        } else if (command == "summary" && args.size() == 1) {
            const issue_tracker::IssueSummary summary = issue_tracker::make_summary(tracker.list_issues());
            issue_tracker::print_summary(summary, std::cout);
        } else if (command == "show" && args.size() == 2) {
            const issue_tracker::Issue issue = tracker.get_issue(std::stoull(args[1]));
            std::cout << "issue #" << issue.id << '\n'
                      << "status: " << issue_tracker::to_string(issue.status) << '\n'
                      << "priority: " << issue_tracker::to_string(issue.priority) << '\n'
                      << "title: " << issue.title << '\n'
                      << "description: " << issue.description << '\n';
        } else if (command == "priority" && args.size() == 3) {
            const uint64_t id = std::stoull(args[1]);
            const issue_tracker::IssuePriority priority = issue_tracker::parse_priority(args[2]);
            tracker.set_priority(id, priority);
            tracker.save();
            std::cout << "set issue #" << id << " priority to " << args[2] << '\n';
        } else if (command == "close" && args.size() == 2) {
            const uint64_t id = std::stoull(args[1]);
            tracker.close_issue(id);
            tracker.save();
            std::cout << "closed issue #" << id << '\n';
        } else if (command == "reopen" && args.size() == 2) {
            const uint64_t id = std::stoull(args[1]);
            tracker.reopen_issue(id);
            tracker.save();
            std::cout << "reopened issue #" << id << '\n';
        } else {
            usage(std::cerr);
            return 2;
        }
    } catch (const std::exception & error) {
        std::cerr << "error: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
