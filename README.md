# 🤖 Dono — Discord TTS Bot

A Discord bot that mimics Twitch-style TTS donation alerts. When someone types `@dono say something funny`, the bot plays a sound effect (vine boom) followed by text-to-speech audio in the voice channel.

## Commands

| Command | What it does |
|---|---|
| `@dono join General` | Join the voice channel named "General" |
| `@dono leave` | Leave the voice channel |
| `@dono say Hello world` | Play alert sound + TTS of "Hello world" |
| `@dono vol 50` | Set volume to 50% (default: 70%) |
| `@dono deepfry on` | Toggle deep-fried audio effect 🔥 |
| `@dono` | Show help |

---

## 🚀 Quick Setup

### 1. Create a Discord Bot

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications)
2. Click **"New Application"** → name it **Dono** → click **Create**
3. Go to the **"Bot"** tab in the left sidebar
4. Click **"Reset Token"** → copy the token (you'll need it in step 4)
5. Scroll down and enable these **Privileged Gateway Intents**:
   - ✅ **Message Content Intent**
   - ✅ **Server Members Intent**
6. Click **Save Changes**

### 2. Invite the Bot to Your Server

1. Go to the **"OAuth2"** tab in the left sidebar
2. Under **"OAuth2 URL Generator"**, select these scopes:
   - ✅ `bot`
3. Under **"Bot Permissions"**, select:
   - ✅ Send Messages
   - ✅ Add Reactions
   - ✅ Connect (voice)
   - ✅ Speak (voice)
4. Copy the generated URL at the bottom and open it in your browser
5. Select your server and click **Authorize**

### 3. Set Up the Bot Token

```bash
cp .env.example .env
```

Open `.env` and replace `paste-your-token-here` with the bot token you copied in step 1.

---

## 🖥️ Running Locally (macOS / Linux)

### Prerequisites

- **Python 3.10+**
- **FFmpeg** — required for audio playback

```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt install ffmpeg

# Arch
sudo pacman -S ffmpeg
```

### Install & Run

```bash
# Create a virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the bot
python bot.py
```

You should see:
```
✅ Dono is online as Dono#1234 (ID: ...)
```

---

## 🐳 Deploy to a Linux VPS (Docker)

The easiest way to run Dono on a server. Requires Docker and Docker Compose.

### Option A: One-Command Deploy

```bash
# 1. Clone/copy the project to your VPS
# 2. Set up your bot token
cp .env.example .env
nano .env  # paste your bot token

# 3. Run the deploy script
chmod +x deploy.sh
./deploy.sh
```

The script will:
- Install Docker if not present
- Check your `.env` is configured
- Build the container and start the bot

### Option B: Manual Docker Compose

```bash
cp .env.example .env
nano .env  # paste your bot token

docker compose up -d --build
```

### Useful Docker Commands

```bash
docker compose logs -f        # View live logs
docker compose restart         # Restart the bot
docker compose down            # Stop the bot
docker compose up -d --build   # Rebuild after code changes
```

---

## 🔊 Customizing the Alert Sound

Replace `sounds/alert.wav` with any WAV or MP3 file and update the `ALERT_SOUND_PATH` in `bot.py`:

```python
ALERT_SOUND_PATH = os.path.join(os.path.dirname(__file__), "sounds", "my_custom_sound.mp3")
```

If you're using Docker, the `sounds/` directory is mounted as a volume, so you can swap the file without rebuilding — just restart:

```bash
docker compose restart
```

---

## 📁 Project Structure

```
dono/
├── bot.py              # Main bot script
├── sounds/
│   └── alert.wav       # Alert sound (vine boom)
├── requirements.txt    # Python dependencies
├── .env.example        # Token template
├── .env                # Your actual token (git-ignored)
├── Dockerfile          # Container build
├── docker-compose.yml  # Container orchestration
├── deploy.sh           # One-command VPS deployment
└── README.md           # This file
```
