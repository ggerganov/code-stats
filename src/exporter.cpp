#include "issue_tracker/exporter.h"

#include <fstream>
#include <stdexcept>

namespace issue_tracker {

void export_issues(const std::vector<Issue> & issues, const std::filesystem::path & destination) {
    if (!destination.parent_path().empty()) {
        std::filesystem::create_directories(destination.parent_path());
    }
    std::ofstream output(destination, std::ios::trunc);
    if (!output) {
        throw std::runtime_error("cannot write issue export: " + destination.string());
    }
    for (const Issue & issue : issues) {
        output << '#' << issue.id << " [" << to_string(issue.status) << "] ["
               << to_string(issue.priority) << "] " << issue.title << '\n'
               << issue.description << '\n';
    }
    if (!output) {
        throw std::runtime_error("failed to write issue export: " + destination.string());
    }
}

}
