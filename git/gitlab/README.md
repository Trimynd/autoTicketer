# git/gitlab/

Creates approved tickets as GitLab issues. Shared rules: [`../README.md`](../README.md).

GitLab-specific mapping:
- `type` and `priority` → issue labels (GitLab issues have no built-in type or priority).
- `assignee` → a GitLab user id on the project.
- Write back the issue's project number (`iid`) as the ticket number.
