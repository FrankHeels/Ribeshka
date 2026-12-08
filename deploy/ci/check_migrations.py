"""Validate ordinary changes, or an exact-tree recovery pushed by the rollback App."""
import json
import os
import re
import subprocess

from deploy.migration_policy import check_git


# CI history reconciliation for exact files verified as applied on Beget in
# release 817f1a53776f62a929f31047e550ec6e37b4a98b on 2026-12-08.
PREAPPLIED_CONTENT_MIGRATIONS = {
    "content/migrations/0010_storefront_copy.py": "138c9f68c113fcad7cdad9fd89aeea651650f7245a7598c71f05de7b88839530",
    "content/migrations/0011_catalog_editorial_update.py": "eb1c53e7a0ce3cb9e2a35a838f8cfb342d05c6703a4cdc84ce73d77016d3d410",
    "content/migrations/0012_remove_demo_copy.py": "f04787c27832cdbd8ef417be0c086b5676129538321eac8f1449014009a4eacf",
    "content/migrations/0013_operator_contact_details.py": "653a127bff988e37858aa826d9e196aafe4444b49929c96ad8a7ac4838749f4b",
}


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def main():
    event = json.loads(open(os.environ["GITHUB_EVENT_PATH"]).read())
    base = os.environ["MIGRATION_BASE"]
    message = git("log", "-1", "--format=%B")
    match = re.search(r"^FishSite-Restore: ([0-9a-f]{40})$", message, re.M)
    sender = event.get("sender", {})
    if (os.environ["GITHUB_EVENT_NAME"] == "push" and match
            and sender.get("type") == "Bot"
            and sender.get("login") == os.environ.get("ROLLBACK_BOT_LOGIN", "")
            and event.get("after") == git("rev-parse", "HEAD")):
        target = match[1]
        subprocess.run(["git", "merge-base", "--is-ancestor", target, "HEAD"], check=True)
        if git("rev-parse", f"{target}^{{tree}}") != git("rev-parse", "HEAD^{tree}"):
            raise ValueError("Rollback must restore exactly the previously verified source tree")
        print("Exact-tree rollback by configured GitHub App")
        return
    if not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        raise ValueError("A real migration baseline is required")
    check_git(base, preapplied=PREAPPLIED_CONTENT_MIGRATIONS)
    print("Migration history and expand policy passed")


if __name__ == "__main__":
    main()
