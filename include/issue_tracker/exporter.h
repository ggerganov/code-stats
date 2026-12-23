#pragma once

#include "issue_tracker/issue.h"

#include <filesystem>
#include <vector>

namespace issue_tracker {

void export_issues(const std::vector<Issue> & issues, const std::filesystem::path & destination);

}
