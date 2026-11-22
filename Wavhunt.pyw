# Double-clic : ouvre Wavhunt dans sa fenêtre, sans console.
import sys

from wavhunt.cli import main

sys.argv = [sys.argv[0], "app", *sys.argv[1:]]
main()
