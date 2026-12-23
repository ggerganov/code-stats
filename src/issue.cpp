#include "issue_tracker/issue.h"

#include <stdexcept>

namespace issue_tracker {

const char * to_string(IssueStatus status) {
    switch (status) {
        case IssueStatus::open:
            return "open";
        case IssueStatus::closed:
            return "closed";
    }
    return "unknown";
}

const char * to_string(IssuePriority priority) {
    switch (priority) {
        case IssuePriority::low:
            return "low";
        case IssuePriority::medium:
            return "medium";
        case IssuePriority::high:
            return "high";
    }
    return "unknown";
}

IssuePriority parse_priority(const std::string & value) {
    if (value == "low") {
        return IssuePriority::low;
    }
    if (value == "medium") {
        return IssuePriority::medium;
    }
    if (value == "high") {
        return IssuePriority::high;
    }
    throw std::invalid_argument("invalid issue priority: " + value);
}

}
