# Going back, and recovering

Every command below changes an environment. Give it to the user with the values filled in, and run it only if they asked you to.

## Production is broken since a release

1. **Did the release cause it?** Compare the time of the first error with the deploy. If it fits, or you aren't sure, go back. You can look for the cause afterwards.
2. **Which revision served before?** The deploy job prints it. Otherwise:

```bash
gcloud run revisions list --service=SERVICE --project=PROJECT --region=REGION
```

3. **Move the traffic back.** It takes seconds, and builds nothing:

```bash
python scripts/deploy.py rollback --project=PROJECT --region=REGION --service=SERVICE --to=REVISION
```

Without the script: `gcloud run services update-traffic SERVICE --to-revisions=REVISION=100`, with the project and the region.

4. **Check** the address that users have, and the errors.
5. **Keep it from coming back.** Stop the pipeline from deploying the same version again, and tell the others.

**What going back doesn't undo:** migrations, data that the new version wrote, messages that it sent, and changes in Terraform. So the previous release has to work with the new schema (`sandhata-db-migrations`). If it can't, going back makes it worse: fix forward.

| What went wrong | The way back |
|---|---|
| Code or image | Traffic to the previous revision |
| A setting or a secret version | The same: a revision keeps its own settings. Then correct the code, or the next deploy brings it back |
| A migration | `sandhata-db-migrations`, `when-it-fails.md` |
| A Terraform change | Revert the commit, and read the new plan: reverting can delete too |
| Something deleted | Below. Reverting makes a new, *empty* one |
| Only a part of the users is affected | A feature flag, if there is one |

## A Terraform apply that failed

- **What was done stays done.** Terraform doesn't go back. The state knows what was finished. Run a plan and see what's left.
- *Error acquiring the state lock:* find out from the message who holds it, and when it began. Wait, or ask them. `force-unlock` only if that run has certainly ended.
- *Already exists:* somebody made it by hand, or an earlier run was cut off. Use an `import` block. Don't delete the real one to make room.
- *Permission denied:* add that single role to the apply account, through code. Not `editor`.
- *The state is damaged or gone:* stop all applies. The bucket keeps older versions: restore the last good one, then plan. An apply with an empty state tries to make everything a second time.

## Backup and restore

**A backup that nobody has restored is a hope.** Write down, with the business: how much data may be lost (minutes), and how long it may take to be back (hours).

- Database: daily backups and point-in-time recovery, kept as long as agreed. Protect the instance from deletion. **Backups can go with the instance:** find out what happens to them when it's deleted, and keep a copy in another project if that matters.
- Buckets: versioning or soft delete, with a rule that removes old versions.
- Secrets, DNS and the state of Terraform belong to it as well. And so does the image: a registry's cleanup rule mustn't delete what production runs or would go back to.

**The exercise,** at least twice a year and after every large change:

1. Restore the backup into a *new* instance, in a separate project, and never over the live one.
2. Start the present release against it. Compare counts and the newest rows with the original.
3. Take the time. Compare it with what was agreed.
4. Write down each step that needed somebody's memory, and put it into the runbook.
5. Delete the copy. It holds personal data, and is as sensitive as the original.

## Trying it out

Practise going back in staging, as part of setting up a service and again after changes to the pipeline: deploy a version whose health check fails, and one that starts well and then gives errors. In both cases, the old revision has to have all the traffic at the end. Note how long it took.
