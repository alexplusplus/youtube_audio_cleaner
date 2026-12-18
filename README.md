# YouTube Audio Cleaner

Downloads YouTube videos and silences the parts where a food supplement brand is mentioned. An LLM finds the mentions in the subtitles; the picture and the video length stay unchanged.

## Requirements

- [uv](https://docs.astral.sh/uv/), which installs the Python dependencies on first run
- [ffmpeg](https://ffmpeg.org/) (`ffmpeg` and `ffprobe`) on `PATH`
- [Deno](https://deno.com/), recommended: yt-dlp uses it for YouTube downloads
- An [OpenRouter](https://openrouter.ai/) API key, see below

## Setting up the OpenRouter API key

The LLM analysis is paid for through your OpenRouter account.

1. Sign in at [openrouter.ai](https://openrouter.ai/) and add credits.
2. Create a key at [openrouter.ai/keys](https://openrouter.ai/keys) and copy it. Setting a credit limit on the key is a good idea.
3. Store it in the `OPENROUTER_API_KEY` environment variable:

   **Windows (PowerShell)**, permanently for your user:

   ```powershell
   [Environment]::SetEnvironmentVariable("OPENROUTER_API_KEY", "your-key", "User")
   ```

   Then open a new terminal; if you use an IDE's terminal, restart the IDE. To set it for the current window only:

   ```powershell
   $env:OPENROUTER_API_KEY = "your-key"
   ```

   **macOS / Linux**: add this line to `~/.zshrc` or `~/.bashrc`, then open a new terminal:

   ```bash
   export OPENROUTER_API_KEY="your-key"
   ```

4. Check that it is set, without showing the key:

   ```powershell
   [bool]$env:OPENROUTER_API_KEY                          # PowerShell: True
   ```

   ```bash
   [ -n "$OPENROUTER_API_KEY" ] && echo set               # macOS / Linux: set
   ```

Treat the key like a password: don't put it in the script or commit it to git. The script doesn't read `.env` files.

| Error | Likely cause |
|---|---|
| `the OPENROUTER_API_KEY environment variable is not set` | The terminal was opened before the key was saved |
| `OpenRouter error 401` | The key is wrong, disabled or deleted |
| `OpenRouter error 402` | Not enough credits |

Requests are labelled "YouTube Audio Cleaner" in your OpenRouter activity. The label is set in `APP_HEADERS` in the script and is marked as hidden, so the app isn't listed publicly.

The key isn't needed for videos that already have an `ID_delete.txt`.

## Usage

```
uv run youtube_audio_cleaner.py VIDEO_ID [VIDEO_ID ...]
```

On Windows, `youtube_audio_cleaner.cmd` does the same. Double-click it to be asked for the videos, or run it with the same options:

```
youtube_audio_cleaner.cmd -r VIDEO_ID
```

When you pass a URL containing `&` to the `.cmd` file from PowerShell, quotes aren't enough: use the video ID instead.

Video IDs and YouTube URLs both work, separated by spaces or commas. Put URLs in quotes, because `&` has a special meaning in most shells. Without any, the script asks for them. Videos are processed one after another, and a failed video doesn't stop the rest.

| Option | Meaning | Default |
|---|---|---|
| `-r`, `--review` | Pause so you can check the list before muting | off |
| `--model` | OpenRouter model | `anthropic/claude-haiku-5.5` |
| `--effort` | `none`, `low`, `medium`, `high`, `xhigh` or `max`; higher is slower and costs more | `high` |
| `--max-height` | Preferred maximum video resolution | `1080` |
| `--output-dir` | Where files are stored | current folder |

## Files

| File | Content |
|---|---|
| `ID.mp4` | Original video |
| `ID.LANG.json3` | Subtitles |
| `ID_delete.txt` | Intervals to mute |
| `ID_modified.mp4` | Video with those intervals silenced; not created if there is nothing to mute |

Existing videos, subtitles and `ID_delete.txt` are reused. `ID_modified.mp4` is overwritten.

### Editing `ID_delete.txt`

Each row is one subtitle segment, ending where the next one starts:

```
00:03:12.480-00:03:16.920 я принимаю магний от Solgar
```

Only the times matter; the text is optional. Add, change or remove rows, either during the `-r` pause or before running the script again. To repeat the LLM analysis, delete the file.

## Which subtitles are used

1. Manual Russian
2. Auto-generated Russian, if the video is in Russian
3. Manual, then auto-generated, in the video's original language
4. Any other language

Machine-translated subtitles are never used. Videos without subtitles are reported as failed.

## Download errors

YouTube sometimes refuses a download with `HTTP Error 403: Forbidden`. The refusals are random, so the script makes up to 7 attempts with new links. Some of them use HLS, which delivers the same video in small pieces; those files can be about twice as large. Parts that finished downloading are kept between attempts.

If the summary still says `FAILED`, try again later or update yt-dlp:

```
uv run --refresh-package yt-dlp --upgrade-package yt-dlp youtube_audio_cleaner.py VIDEO_ID
```

You can also save the video yourself as `ID.mp4` in the output folder; the script then skips the download.

## Limitations

- **Some mentions are missed.** Speech recognition can turn a brand into ordinary words (for example "NOW" into "на вкус"). Use `-r` when completeness matters.
- **Whole segments are muted,** including neighbouring words, music and background sound.
- **Only segments that name a brand are muted,** not the rest of an advertisement.

## Tests

```
uv run test_youtube_audio_cleaner.py
```
