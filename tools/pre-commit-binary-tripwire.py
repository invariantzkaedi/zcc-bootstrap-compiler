#!/usr/bin/env python3
import sys
import os
import subprocess

# Root-level files that are explicitly allowed to have no extension or custom extension
ALLOWED_ROOT_NAMES = {
    "Makefile",
    "Makefile.dbg",
    "Makefile.ir",
    "Makefile.release",
    "Makefile.zld",
    "CODEOWNERS",
    "Dockerfile",
    "LICENSE",
    "char",  # tracked empty file — origin: see git log -- char
    "pyproject.toml"
}

ALLOWED_EXTENSIONS = {
    ".c", ".h", ".inc", ".py", ".md", ".txt", ".json", ".yaml", ".yml",
    ".sh", ".bat", ".patch", ".gitignore", ".gitattributes", ".xml",
    ".html", ".js", ".tsv", ".css", ".toml"
}

def is_binary(filepath):
    """Check if a file is binary by searching for null bytes."""
    try:
        with open(filepath, 'rb') as f:
            chunk = f.read(1024)
            return b'\x00' in chunk
    except Exception:
        return False

def _to_wsl_path(raw_path):
    """Translate a Windows drive path (H:/... or H:\\...) to WSL /mnt/h/... when on Linux."""
    s = raw_path.replace("\\", "/")
    if sys.platform.startswith("linux") and len(s) >= 2 and s[1] == ":" and s[0].isalpha():
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s


def _resolve_git_env():
    """Return a worktree-aware env dict for git subprocess calls."""
    env = os.environ.copy()
    if env.get("GIT_DIR"):
        return env
    dot_git = os.path.join(os.getcwd(), ".git")
    if os.path.isfile(dot_git):
        try:
            with open(dot_git, "r", encoding="utf-8", errors="replace") as fh:
                line = fh.read().strip()
            if line.startswith("gitdir:"):
                raw_gd = line.split(":", 1)[1].strip()
                env["GIT_DIR"] = _to_wsl_path(raw_gd)
                env["GIT_WORK_TREE"] = os.getcwd()
        except Exception as e:
            print(f"Error reading worktree .git pointer: {e}", file=sys.stderr)
            sys.exit(2)
    return env


def get_staged_files():
    """Get list of staged files from git diff --cached --diff-filter=d --name-only (fail-closed)."""
    try:
        res = subprocess.run(
            ["git", "diff", "--cached", "--diff-filter=d", "--name-only"],
            capture_output=True, text=True, check=True, env=_resolve_git_env()
        )
        return [f.strip() for f in res.stdout.splitlines() if f.strip()]
    except Exception as e:
        print(f"Error fetching staged files: {e}", file=sys.stderr)
        sys.exit(2)

def main():
    staged_files = get_staged_files()
    failed = False

    for rel_path in staged_files:
        if not os.path.exists(rel_path):
            continue  # deleted files are fine
        
        # Check size (e.g. limit to 1MB = 1,048,576 bytes)
        size_bytes = os.path.getsize(rel_path)
        if size_bytes > 1024 * 1024:
            print(f"❌ REJECTED: File '{rel_path}' is too large ({size_bytes / 1024 / 1024:.2f} MB). Maximum size is 1.00 MB.", file=sys.stderr)
            failed = True
            continue

        # Check files staged at the root
        dirname = os.path.dirname(rel_path)
        if dirname == "":
            filename = os.path.basename(rel_path)
            _, ext = os.path.splitext(filename)
            
            # Allow .gitignore, .gitattributes, etc.
            if filename.startswith('.'):
                continue
                
            # If not an allowed root name and not an allowed extension
            if filename not in ALLOWED_ROOT_NAMES and ext not in ALLOWED_EXTENSIONS:
                print(f"❌ REJECTED: Staging binary or non-whitelisted file '{rel_path}' at repository root is blocked.", file=sys.stderr)
                failed = True
                continue

            # Check if it contains binary signatures (null bytes)
            if is_binary(rel_path):
                print(f"❌ REJECTED: Staged file '{rel_path}' contains binary data.", file=sys.stderr)
                failed = True
                continue

    if failed:
        print("\nUse subdirectories (e.g., tests/, experiments/, tools/) for temporary files and binaries.", file=sys.stderr)
        print("Ensure temporary binaries are ignored in .gitignore.", file=sys.stderr)
        sys.exit(1)

    sys.exit(0)

if __name__ == "__main__":
    main()
