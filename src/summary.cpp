#include "issue_tracker/summary.h"

#include <ostream>

namespace issue_tracker {

IssueSummary make_summary(const std::vector<Issue> & issues) {
    IssueSummary summary;
    for (const Issue & issue : issues) {
        switch (issue.status) {
            case IssueStatus::open:
                ++summary.open;
                break;
            case IssueStatus::closed:
                ++summary.closed;
                break;
        }
        switch (issue.priority) {
            case IssuePriority::low:
                ++summary.low;
                break;
            case IssuePriority::medium:
                ++summary.medium;
                break;
            case IssuePriority::high:
                ++summary.high;
                break;
        }
    }
    return summary;
}

void print_summary(const IssueSummary & summary, std::ostream & output) {
    output << "open: " << summary.open << '\n'
           << "closed: " << summary.closed << '\n'
           << to_string(IssuePriority::low) << ": " << summary.low << '\n'
           << to_string(IssuePriority::medium) << ": " << summary.medium << '\n'
           << to_string(IssuePriority::high) << ": " << summary.high << '\n';
}

}
