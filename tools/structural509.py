"""Replicate through the optional backend selector; reuse the 504 harness."""
import sys
from tools import structural504 as harness

TASKS=harness.schedule(799_000_000,509731)
if __name__=='__main__':
    if sys.argv[1]=='report':harness.report(tasks=TASKS,prefix='structural509')
    else:harness.run(sys.argv[1],int(sys.argv[2]),sys.argv[3],tasks=TASKS,prefix='structural509',routed=True)
