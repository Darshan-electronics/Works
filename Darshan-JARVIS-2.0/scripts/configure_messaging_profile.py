#!/usr/bin/env python3
"""Interactive local setup for the JARVIS message-reply profile."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.messaging_hub import save_owner_profile, update_contact


def read_multiline(prompt: str) -> str:
    print(prompt)
    print("(Enter one line at a time. Enter a single . on its own line to finish.)")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == ".":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def main() -> int:
    print("\nDARSHAN JARVIS — PERSONAL COMMUNICATION PROFILE")
    print("This information is saved in the local JARVIS SQLite database.")
    print("Do not enter passwords, OTPs, API keys, payment details or private secrets.\n")

    owner_name = input("What name should JARVIS use for you? ").strip()
    if not owner_name:
        print("A display name is required.")
        return 2

    profile = read_multiline(
        "\nWhat should JARVIS know when drafting messages?\n"
        "Examples: what you study/work on, current projects, preferences, "
        "known commitments, languages, and facts you explicitly authorize it to use."
    )
    style = input(
        "\nHow should your replies sound? [Short, friendly, natural and polite] "
    ).strip() or "Short, friendly, natural and polite."

    result = save_owner_profile(owner_name, profile, style)
    print("\n" + result["message"])

    while input("\nAdd a contact profile? [y/N] ").strip().lower() in {"y", "yes"}:
        provider = input("Provider ID (e.g. telegram, slack, whatsapp, gmail): ").strip().lower()
        remote_id = input("Provider contact ID (chat/user ID or email address): ").strip()
        display_name = input("Contact display name: ").strip()
        relationship = input("Your relationship to this person: ").strip()
        notes = read_multiline(
            "What should JARVIS know about this contact/conversation? "
            "(Only appropriate facts you want it to use.)"
        )
        try:
            update_contact(provider, remote_id, display_name, relationship, notes)
            print("Contact notes saved locally.")
        except ValueError as exc:
            print("Could not save contact: " + str(exc))

    print("\nProfile setup complete.")
    print("JARVIS will use approved profile facts and saved contact notes when drafting.")
    print("Every outgoing message still requires your separate approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
