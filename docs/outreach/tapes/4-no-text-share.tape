# One terminal segment of the Monday backfill demo (docs/outreach/backfill-demo.md).
# Rendered by docs/outreach/backfill_demo_dry_run.py, which makes the made-up
# history and sets the DEMO_* variables below; run by hand, vhs would find none.
# The typed command must match the beat of the same name in that script
# (tests/repository/test_backfill_demo_dry_run.py checks it).

Set Shell bash
Set Width 1280
Set Height 720
Set FontSize 22
Set TypingSpeed 40ms

# Setup the viewer never sees: a short prompt, a plain `goodall`, the made-up home folder.
Hide
Type "export PS1='$ '"
Enter
Type "alias goodall='$DEMO_PYTHON -m goodall'"
Enter
Type "cd $HOME"
Enter
Type "clear"
Enter
Show

Type "goodall export metadata --since $DEMO_SINCE --repo $DEMO_APP --output $DEMO_EXPORT"
Sleep 500ms
Enter
Sleep 8s
# A pause on the result.
Sleep 4s
