# FengYun AI image-generation setup

Use an existing image tool or connect sponsor FengYun AI for new slides. Rebuilding existing slides needs no image generation.

## Step 1: Get a key (about a minute)

1. Sign up and log in at [fyai.uk](https://fyai.uk/?utm_source=github&utm_medium=docs&utm_campaign=slidemuse).
2. Top up your balance in the console. The listed example is ¥0.02 per image. Check the console for current rates.
3. Create an API key and pick the "GPT（福利）" or "GPT不降智" group. Do not pick "不降智claude" — that group does not support image generation.

## Step 2: Enter the key locally

Run this in a terminal from the skill directory. Paste the key at the hidden prompt and press Enter. Keep it out of chat and command history.

```sh
python slidemuse.py generate fyai-setup --prompt-key
```

FengYun AI defaults to GPT Image 2.6 Sunburst (`gpt-image-2.6-sunburst`) for both style previews and final slides. Updating SlideMuse does not overwrite a saved model. Rerun the command above to switch an existing FengYun setup. The config is written to a user-level `.env`; your key never enters the repository. Generation still follows SlideMuse's normal flow: confirm content, pick a style, then generate and review page by page.