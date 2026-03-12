"""
GitHubClient — Thin wrapper around PyGithub for PR operations.
Handles: fetching PR file diffs, posting comments, setting commit status.
"""

import logging
from github import Github, GithubException

logger = logging.getLogger("github_client")


class GitHubClient:

    def __init__(self, token: str):
        if not token:
            raise ValueError("GITHUB_TOKEN is required for GitHub integration.")
        self._gh = Github(token)
        logger.info("GitHubClient: authenticated.")

    def get_pr_files(self, repo_name: str, pr_number: int) -> list[dict]:
        """
        Returns list of {filename, patch, additions, deletions, status}.
        Only returns files with actual patch content (excludes binary files).
        """
        try:
            repo = self._gh.get_repo(repo_name)
            pr   = repo.get_pull(pr_number)
            files = []
            for f in pr.get_files():
                if f.patch:   # skip binary/deleted-only files
                    files.append({
                        "filename":  f.filename,
                        "patch":     f.patch,
                        "additions": f.additions,
                        "deletions": f.deletions,
                        "status":    f.status,
                    })
            logger.info(f"Fetched {len(files)} file(s) from PR #{pr_number}.")
            return files
        except GithubException as e:
            logger.error(f"get_pr_files failed: {e}")
            return []

    def post_comment(self, repo_name: str, pr_number: int, body: str) -> bool:
        """Posts a review comment on the PR. Returns True on success."""
        try:
            repo = self._gh.get_repo(repo_name)
            pr   = repo.get_pull(pr_number)
            pr.create_issue_comment(body)
            logger.info(f"Posted comment on PR #{pr_number}.")
            return True
        except GithubException as e:
            logger.error(f"post_comment failed: {e}")
            return False

    def update_status(
        self,
        repo_name:   str,
        pr_number:   int,
        state:       str,   # "success" | "failure" | "pending" | "error"
        description: str,
        context:     str = "AI PR Reviewer",
    ) -> bool:
        """
        Sets a commit status on the HEAD commit of the PR.
        state must be one of: success, failure, pending, error.
        """
        try:
            repo   = self._gh.get_repo(repo_name)
            pr     = repo.get_pull(pr_number)
            commit = repo.get_commit(pr.head.sha)
            commit.create_status(
                state=state,
                description=description[:140],  # GitHub limit
                context=context,
            )
            logger.info(f"Set status '{state}' on PR #{pr_number} HEAD commit.")
            return True
        except GithubException as e:
            logger.error(f"update_status failed: {e}")
            return False

    def get_pr_info(self, repo_name: str, pr_number: int) -> dict:
        """Returns basic PR metadata."""
        try:
            repo = self._gh.get_repo(repo_name)
            pr   = repo.get_pull(pr_number)
            return {
                "title":  pr.title,
                "author": pr.user.login,
                "branch": pr.head.ref,
                "url":    pr.html_url,
            }
        except GithubException as e:
            logger.error(f"get_pr_info failed: {e}")
            return {}
