# Running it every day

One command does the pass of the day:

```bash
python run.py
```

It takes what is waiting in the drop folder, files it, and rebuilds the report from the accepted files.
Run it twice and nothing changes: there is nothing left in the folder the second time, and the report is rebuilt
from the same files.

**Nothing in this repository is scheduled.** The command lines below are ready to use, and none of them has been
run: no task exists on any machine and the daily trigger of the GitHub workflow is commented out.

## When to run it

In the evening, after working hours: 19:00 in the examples. A file dropped during the day is then counted as
received that day, and "due on the 5th" means what it says. With a morning run, a file dropped on the 5th in the
afternoon would be taken on the 6th and counted one day late.

## Windows: Task Scheduler

Replace `C:\path\to\auditable-kpi-reporting` with the folder of the repository.

Create the task (every day at 19:00, under the current user):

```powershell
schtasks /Create /TN "KPI reporting daily run" /SC DAILY /ST 19:00 /TR "cmd /c cd /d C:\path\to\auditable-kpi-reporting && py -3.12 run.py >> data\daily_run.log 2>&1"
```

Check it, run it once by hand, remove it:

```powershell
schtasks /Query /TN "KPI reporting daily run" /V /FO LIST
```

```powershell
schtasks /Run /TN "KPI reporting daily run"
```

```powershell
schtasks /Delete /TN "KPI reporting daily run" /F
```

What to know before arming it:

- The task runs only when the computer is on and the user is logged in. For a real team the command belongs on a
  server, or the task must be created with a service account (`/RU`).
- A day missed because the computer was off is not caught up by this command line. In the Task Scheduler window,
  tick "Run task as soon as possible after a scheduled start is missed".
- The output of each run is appended to `data\daily_run.log`, which is not committed.

## Linux or macOS: cron

```
0 19 * * *  cd /path/to/auditable-kpi-reporting && python run.py >> data/daily_run.log 2>&1
```

## GitHub Actions

`.github/workflows/pipeline.yml` holds the daily trigger, commented out:

```yaml
  # schedule:
  #   - cron: "0 18 * * *"
```

Removing the two `#` and pushing the file makes GitHub start the workflow every day at 18:00 UTC.

Be clear about what that does: on GitHub there is no drop folder with real files (the folder is not committed, on
purpose), so the scheduled job replays the demonstration and runs the tests. It proves every day that the code
still works; it does not read anyone's files. Reading real files from GitHub Actions needs one more step before
`python run.py`: bring the content of the shared folder to the runner (a SharePoint or OneDrive sync, a storage
bucket), and send the outputs back afterwards.

## Using a real folder

The drop folder is `drop_folder/` inside the repository by default. To use a shared folder instead, set the
environment variable `KPI_DROP_FOLDER` to its path before running the command:

```powershell
$env:KPI_DROP_FOLDER = "\\fileserver\reporting\drop_folder"; py -3.12 run.py
```

The three sub-folders and the register are created there at the first run; copy `READ_ME_FIRST.md` and
`templates/` next to them for the teams. `python replay.py` refuses to run when this variable is set: the
demonstration never touches a real folder.

## If a run fails

- A file with a problem never stops the run: it is refused and set aside, and the report is built without it.
- If a control on the model fails (for example a month that no longer reconciles), the run stops before writing
  anything: the report of the day before stays in place, and the run log says which control stopped it.
