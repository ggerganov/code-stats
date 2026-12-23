#include "issue_tracker/issue.h"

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

}
