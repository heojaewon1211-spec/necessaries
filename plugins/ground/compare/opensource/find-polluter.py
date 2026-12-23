# From superpowers find-polluter.sh: which test leaves this file behind?
import glob
import os
import subprocess
import sys

if len(sys.argv) != 3:
    sys.exit("usage: find-polluter FILE_TO_CHECK TEST_PATTERN")
target, pattern = sys.argv[1:]
print(f"🔍 Searching for test that creates: {target}\nTest pattern: {pattern}\n")
tests = sorted(glob.glob(pattern.removeprefix("./"), recursive=True))
print(f"Found {len(tests)} test files\n")
for i, test in enumerate(tests, 1):
    if os.path.lexists(target):
        print(f"⚠️  Pollution already exists before test {i}/{len(tests)}\n   Skipping: ./{test}")
        continue
    print(f"[{i}/{len(tests)}] Testing: ./{test}")
    subprocess.run(["npm", "test", "./" + test], capture_output=True)
    if os.path.lexists(target):
        print(f"\n🎯 FOUND POLLUTER!\n   Test: ./{test}\n   Created: {target}\n\nPollution details:")
        print(subprocess.run(["ls", "-la", target], capture_output=True, text=True, check=True).stdout.strip())
        print(f"\nTo investigate:\n  npm test ./{test}    # Run just this test\n  cat ./{test}         # Review test code")
        sys.exit(1)
print("\n✅ No polluter found - all tests clean!")
