"""Write the Linux install.sh release asset for a tagged DeskHelm commit."""

import argparse
import re
import subprocess
import sys
import tomllib


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="release tag, for example v1.2.3")
    args = parser.parse_args()
    tag = args.tag
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        parser.error("expected a vMAJOR.MINOR.PATCH tag")
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"], text=True
        ).strip()
        project = subprocess.check_output(["git", "show", f"{commit}:pyproject.toml"], text=True)
        template = subprocess.check_output(["git", "show", f"{commit}:install.sh"], text=True)
    except subprocess.CalledProcessError:
        parser.error("the tag must contain pyproject.toml and install.sh")
    if tomllib.loads(project)["project"]["version"] != tag[1:]:
        parser.error("tag and package version differ")
    for key, value in (("release_tag", tag), ("release_commit", commit)):
        template, count = re.subn(f"^{key}=''$", f"{key}='{value}'", template, flags=re.MULTILINE)
        if count != 1:
            parser.error(f"expected one {key} placeholder in the tagged installer")
    sys.stdout.write(template)


if __name__ == "__main__":
    main()
