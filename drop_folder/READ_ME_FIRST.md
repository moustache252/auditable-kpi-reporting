# Where to put your monthly file

**You do one thing: put your file in the folder `1_drop_your_file_here`. Nothing else.**

No e-mail to send, no form to fill in, no name to respect. The report updates itself from what is in that folder.

## What to drop

One file per month, by the **5th of the following month**.

| Your team | Your file | Start from this template |
|---|---|---|
| Core Banking Operations | The ledger extract of the month | `templates/ledger_extract_TEMPLATE.csv` |
| Card Operations | The processor settlement file of the month | `templates/processor_settlement_TEMPLATE.csv` |
| Customer Data | The customer export at the end of the month | `templates/customer_export_TEMPLATE.csv` |
| Finance Controlling | The fee budget of the month | `templates/fee_budget_TEMPLATE.xlsx` |

Excel (`.xlsx`) or CSV, as you prefer.

## What happens next

Every evening the automation empties `1_drop_your_file_here` and looks at each file.

- **The file is right.** It is moved to `2_accepted`, in the folder of your team and of the month. The report and the
  dashboard are rebuilt the same evening.
- **The file has a problem.** It is moved to `3_refused`. Next to it you find a small text file with the same name
  ending in `.WHY.txt`: it says what is wrong and what to do. Nothing from a refused file enters the report.
  Correct your file and drop it again.

You can check at any time what was received: `file_register.csv` lists every file, with the date, the month it
covers, the number of rows, and whether it was accepted.

## Six things that keep a file from being refused

1. **Keep the headers of the template.** A title above them is fine. Renamed or translated headers are refused.
2. **One file, one month.** Not two months in one file, and not a month that is still running.
3. **Dates written year-month-day**: `2026-11-30`. A real date cell in Excel is fine too.
4. **A point for decimals**: `12.50`, not `12,50`.
5. **A table, not a picture of a table.** A PDF, a screenshot or a Word document cannot be read.
6. **Close the file before you leave.** A file still open in Excel is taken at the next run.

The name of the file does not matter: the automation reads what is inside. If the name does mention a month, it
must be the month of the rows (a file called `settlement_2026-11` that holds October rows is refused).

## If you drop the same file twice

No harm done. The second copy is refused as a duplicate and nothing is counted twice.

## If you need to correct a file that was accepted

Drop the corrected file. It replaces the first one in the report; the first one stays in `2_accepted`, and the
register says which file replaced which.

## What a refusal says, and what to do

| The note says | What to do |
|---|---|
| The file cannot be read as a table | Save it as Excel (`.xlsx`) or CSV and drop it again |
| The file is empty | Fill it in, then drop it again |
| The file does not look like any of the four files | Start from the template of your team |
| A column is missing | Put the column back, with the header of the template |
| The headers were changed | Put the headers of the template back, exactly as written |
| The dates cannot be read | Write them year-month-day, for example `2026-11-30` |
| The file mixes several months | Drop one file per month |
| The name says one month, the rows another / the month is not over | Check the month of your export |
| A column must hold a number (or a date) and some rows do not | Correct the rows listed in the note |
| The same reference appears more than once | Remove the repeated rows |
| This file is already in the report | Nothing to do |
