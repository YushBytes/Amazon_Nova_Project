# Running NovaFlow: checks, backups, restarts, rollback

Nothing here is scheduled or active until you set it up. Commands run from the
repository root and need Docker and Python.

## Is it healthy?

```powershell
python scripts/ops_check.py --backups D:\novaflow-backups
```

One line per check, then an exit code: `0` healthy, `1` warning, `2` something
is down. `--json` prints the same for a monitoring tool. It only reads.

| Check | Warns or fails when |
| :-- | :-- |
| api | it does not answer, or its database is unreachable |
| worker | no worker has reported in, or a job lost its worker |
| queue | the oldest job has waited over 30 minutes (`--max-wait-minutes`) |
| analyses | in 24 hours, failures equal or outnumber finished analyses |
| model | Ollama does not answer, or the model is missing |
| disk, memory | under 5 GB, under 1.5 GB |
| backup | none, or older than 2 days |

Logs: `docker compose logs --since 1h worker`. Each service keeps at most
50 MB (five files of 10 MB), so copy anything you need for longer. Logs hold
counts, ids and error types; never passwords, tokens or media links.

## Back up

```powershell
python scripts/backup.py create D:\novaflow-backups --keep 7
```

- Stops the app while it copies, then starts it again, so accounts and media
  describe the same moment. Browsers see the app as unavailable meanwhile.
  A running analysis resumes afterwards.
- Verifies the new backup before removing old ones. `--keep` only ever removes
  complete backups that this script made in that folder.
- **Keep a private copy of `.env` somewhere else.** Media is encrypted with
  `NOVAFLOW_S3_SSE_KEY` from that file. Without it the backup's videos cannot
  be read, by anyone.
- A backup contains personal data. Use an encrypted disk, and never commit it.

Suggested retention: 7 daily copies, plus one a week kept on another disk.

## Restore

```powershell
python scripts/backup.py verify  D:\novaflow-backups\novaflow-backup-<time>
python scripts/backup.py restore D:\novaflow-backups\novaflow-backup-<time> --project novaflow-restored
docker compose stop
docker compose -p novaflow-restored up -d
```

Restore fills new volumes and refuses existing ones. The old data stays where
it was until you decide to remove it. Practise this once a month: a backup
nobody has restored is a guess.

**Tested on 2026-12-24**, on the production-mode demo stack: 626 documents and
22.4 MB. Backup took 31 s and restore 23 s. The restored copy started, accepted
the same sign-in, and played both sampled videos byte for byte, with the same
issues. A second restore into the same volumes was refused. The owner's own
data was not used, and no backup of it has been made.

## Schedule it

**Windows** (Task Scheduler; replace both paths, and run it while signed in,
because Docker Desktop needs your session):

```powershell
schtasks /Create /TN "NovaFlow backup" /SC DAILY /ST 03:00 /TR "cmd /c cd /d C:\path\to\repo && python scripts\backup.py create D:\novaflow-backups --keep 7 >> D:\novaflow-backups\log.txt 2>&1"
```

**Linux** (crontab):

```text
0 3 * * *    cd /srv/novaflow && python3 scripts/backup.py create /srv/backups --keep 7 >> /var/log/novaflow-backup.log 2>&1
*/5 * * * *  cd /srv/novaflow && python3 scripts/ops_check.py --json --backups /srv/backups >> /var/log/novaflow-check.log
```

To be told about a problem, let whatever runs the check act on its exit code.

## Stop, restart, roll back

| Need | Command | Effect |
| :-- | :-- | :-- |
| Stop | `docker compose stop` | The worker gets 40 s to hand back its job. Data is kept |
| Restart one part | `docker compose restart worker` | Safe at any time; the job is picked up again |
| Update | back up, `git pull`, `docker compose up --build -d` | Data is kept |
| Roll back | `git checkout <previous commit>`, `docker compose up --build -d` | Data is kept; new fields are ignored by older code |
| Delete everything | `docker compose down -v` | **Deletes all accounts and media** |

In a OneDrive folder, build with the command in the [README](../../README.md#getting-started).

A crashed container restarts up to five times, then stays stopped so the fault
is visible. After a reboot, start the app with `docker compose up -d`.

## When something is wrong

| Sign | Do this |
| :-- | :-- |
| `model down` | Start Ollama; `ollama pull qwen3.5:4b`; then "Retry analysis" |
| Build says `invalid file request` | OneDrive placeholder files. Use the [README](../../README.md#getting-started) command |
| `worker down` | `docker compose logs --tail 50 worker`, then `docker compose up -d worker` |
| Queue keeps growing | One video runs at a time. See [CAPACITY.md](../quality/CAPACITY.md) |
| Uploads answer 403 | `.env` changed. Restore the previous storage credentials |
| Someone forgot a password | `docker compose exec api python account_tokens.py recover EMAIL` |
| Someone needs an account | `docker compose exec api python account_tokens.py invite EMAIL` |
