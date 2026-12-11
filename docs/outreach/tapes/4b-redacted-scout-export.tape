# One terminal segment of the Monday backfill demo (docs/outreach/backfill-demo.md).
# Rendered by docs/outreach/backfill_demo_dry_run.py, which makes the made-up
# history and sets the DEMO_* variables below; run by hand, vhs would find none.
# The typed command must match the beat of the same name in that script
# (tests/repository/test_backfill_demo_dry_run.py checks it).

Set Shell bash
Set Width 1280
# Taller and smaller than the other tapes: the redaction summary is about 40 lines, and
# the last frame has to show it from its first line to the viewer command.
Set Height 1000
Set FontSize 18
Set TypingSpeed 40ms

# Setup the viewer never sees: a short prompt, a plain `goodall`, the made-up home folder.
Hide
Type "export PS1='$ '"
Enter
Type "alias goodall='$DEMO_PYTHON -m goodall'"
Enter
Type "export GOODALL_CONFIG_DIR=$DEMO_CONFIG"
Enter
Type "cd $HOME"
Enter
Type "clear"
Enter
Show

Type "goodall export scout --redact"
Sleep 500ms
Enter
# The redacted Scout export loads the scout extra and takes far longer than a
# fixed sleep can promise. Wait for the last thing it prints, the viewer command:
# the output is taller than the screen, so its first lines scroll away.
Wait+Screen@90s /scout view -T/
# A pause on the result.
Sleep 4s
