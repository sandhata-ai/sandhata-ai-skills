# Posting the review

The rule: **one review, with the summary as its body and every finding as an inline comment.** The summary appears at the top of the PR conversation, and the inline comments sit on the lines they concern.

## GitHub (`gh`)

### 1. Collect what you need

```bash
PR=123
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
HEAD_SHA=$(gh pr view "$PR" --json headRefOid -q .headRefOid)
gh pr diff "$PR" > /tmp/pr.diff          # line numbers come from the new side of this diff
```

Inline comments must target lines that are **in the diff** (added or context lines) on the `RIGHT` (new) side. For a multi-line finding, use `start_line` plus `line`.

### 2. Write the review payload

```json
{
  "commit_id": "<HEAD_SHA>",
  "event": "REQUEST_CHANGES",
  "body": "❌ Changes requested: hard-coded API key in app/prompts.py and 3 uncovered changed lines (96.4% changed, 81.2% total; standard is 100%).\n2 blockers, 1 major. See inline comments.\nReviewed by: Claude Opus",
  "comments": [
    {
      "path": "app/prompts.py",
      "line": 42,
      "side": "RIGHT",
      "body": "**[BLOCKER] Hard-coded secret**\nA payment-provider live key (`sk_live_…a91f`) is in prompt text.\nScenario: …\nFix: …"
    },
    {
      "path": "app/routers/calls.py",
      "start_line": 88,
      "line": 95,
      "side": "RIGHT",
      "body": "**[BLOCKER] Uncovered changed lines 88-95**\nNo unit test reaches the 404 branch.\nFix: add a test for an unknown call ID."
    }
  ]
}
```

`event` is one of:
- `REQUEST_CHANGES`: any BLOCKER or MAJOR finding
- `APPROVE`: no BLOCKER or MAJOR findings, and the review isn't preliminary (`SKILL.md`, step 5)
- `COMMENT`: use this when you can't approve or request changes, for example when the PR was opened from the account you post with (GitHub refuses both there). If you wrote the change yourself, give no verdict (`SKILL.md`, "Model"). The summary still starts with ✅ Approved or ❌ Changes requested. Also use it when nothing blocks but the review is preliminary. That summary starts with ⚠️ Preliminary, not approved.

### 3. Post it

```bash
gh api --method POST "repos/$REPO/pulls/$PR/reviews" --input review.json
```

Write `review.json` to a temporary file. Check that it's valid JSON first (`python3 -m json.tool review.json`).

### Comments on lines that aren't in the diff

- A **committed `.env` or key file**: comment on line 1 of that file, since the whole file is added and therefore in the diff.
- A problem in **unchanged code** that the change makes reachable: comment on the changed line that creates the exposure, and name the unchanged location in the text.
- A **package-wide** finding (total coverage below 100%, a missing CI gate): the summary states it, and an inline comment goes on the most relevant changed line, such as the test file or the config. If there's truly no changed line to anchor it to, it's the one thing the summary may carry on its own.

### Limits and etiquette

- Keep each inline comment short: a title line, the scenario, the fix.
- One review per pass. Don't post a stream of separate comments.
- On re-review, resolve or reply to your earlier threads rather than duplicating them.

## Azure DevOps, GitLab and others

Use the same structure: a top-level summary thread first, then one thread per finding on the file and line.
- **Azure DevOps:** `az repos pr` with a thread per finding (`threadContext.filePath` and `rightFileStart.line`), and vote `-10` (rejected) or `10` (approved). A preliminary review doesn't vote.
- **GitLab:** `glab mr note` for the summary, and discussions with a `position` per finding.

## No posting access

Return the review in your reply. Put the summary block first, then each finding as:

```
path/to/file.py:42  [BLOCKER] Hard-coded secret
  Scenario: …
  Fix: …
```
