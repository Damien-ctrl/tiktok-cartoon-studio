# Muse production packs

[Episode 1 · The Hidden Page](packs/episode_1_the_hidden_page.md)

Use Python 3.10 or later. Run locally from this folder.

- `python make_pack.py --show 1` prints an existing pack without advancing the series.
- `python make_pack.py --dry-run --mock` checks standalone and multipart tracking in temporary databases.
- `python make_pack.py` saves the next episode to `packs/` and prints it. Keep the Markdown and database together.

The saved Clara premiere uses local writing and requires no API call. For new writing install python-dotenv and configure GEMINI_API_KEY in the ignored .env file. Only set FREE_ONLY_CONFIRMED=true after confirming the key cannot incur charges. This is a user attestation. The program cannot inspect billing. It sends story context to Gemini 3.5 Flash Lite and stops on failure.

PACKED means the prompts are ready. The series counter advances on packing. No video is rendered or published. The legacy renderer workflow is manual only. Keep it separate from pack production. Muse generation is a separate manual step subject to your account allowance.

The database rejects duplicate series premises, episode slots and scripts using normalized text. The generator checks character names and saved descriptions across series and preserves cast references within a series. Review paraphrased stories or renamed lookalikes manually.
