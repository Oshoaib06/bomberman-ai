"""All game constants in one place. No magic numbers anywhere else."""

from __future__ import annotations

# --------------------------------------------------------------------------- grid
GRID_WIDTH = 15
GRID_HEIGHT = 13

# --------------------------------------------------------------------------- timing
TICK_RATE = 10                  # logic ticks per second
RENDER_FPS = 60                 # frames drawn per second (logic still runs at TICK_RATE)
MAX_CATCHUP_TICKS = 3           # logic ticks run at most per frame after a slow frame
PLAYER_MOVE_TICKS = 2           # player moves at most one tile every N ticks
PLAYER_MIN_MOVE_TICKS = 1       # fastest possible player (after speed-ups)
ENEMY_MOVE_TICKS = 3            # default enemy speed (configurable per enemy)
# Each enemy type has its own speed: the Sprinter is as fast as the player, the Strategist is slow
# but plans ahead.
ENEMY_MOVE_TICKS_BY_KIND = {"sprinter": 2, "hunter": 3, "strategist": 4, "minimax": 3, "random": 3}
BOMB_FUSE_TICKS = 30            # 3 s at 10 ticks/s
FLAME_TICKS = 5                 # how long a flame stays on a cell
RESPAWN_INVULN_TICKS = 20       # grace period after losing a life

# --------------------------------------------------------------------------- player
PLAYER_START_BOMBS = 1
PLAYER_START_RANGE = 2
PLAYER_LIVES = 3
MAX_BOMBS = 8
PLAYER_START_KICK = True        # every level starts able to kick bombs (E)
BOMB_SLIDE_TICKS = 1            # a kicked bomb moves one tile every N ticks
MAX_RANGE = 10

# --------------------------------------------------------------------------- level generation
DEFAULT_SEED = 1
SOFT_WALL_DENSITY = 0.6
POWERUP_DROP_CHANCE = 0.25
# Relative weights of the power-up kinds hidden under soft walls.
POWERUP_WEIGHTS = {"bomb": 0.34, "range": 0.34, "speed": 0.18, "kick": 0.14}
PLAYER_SPAWN = (1, 1)
# Enemy spawns are taken from this list in order. All are (odd, odd) cells far from the player.
ENEMY_SPAWN_CANDIDATES = [(13, 11), (13, 1), (1, 11), (7, 11), (13, 7), (7, 7)]

# --------------------------------------------------------------------------- levels
# Enemy mix per level (keys are registry names, see ai/registry.py).
LEVELS = {
    1: ["sprinter", "sprinter", "sprinter"],
    2: ["sprinter", "sprinter", "hunter", "hunter"],
    3: ["hunter", "hunter", "strategist", "strategist"],
    4: ["sprinter", "hunter", "strategist", "minimax"],
}
LEVEL_NAMES = {1: "Warm-up", 2: "The Hunt", 3: "Outsmarted", 4: "Final Exam"}
# Starting loadout per campaign level (bombs, blast range), like the power-ups a player would
# have collected on the way; it keeps the difficulty curve smooth as the enemies get smarter.
LEVEL_LOADOUT = {1: (1, 2), 2: (2, 2), 3: (2, 3), 4: (3, 3)}
LEVEL_SEED_STRIDE = 1000        # campaign level L uses layout seed seed*STRIDE + L (own map per level)

# --------------------------------------------------------------------------- score
SCORE_ENEMY = {"sprinter": 100, "hunter": 200, "strategist": 300, "minimax": 300, "random": 50}
SCORE_ENEMY_DEFAULT = 100
SCORE_SOFT_WALL = 10
SCORE_POWERUP = 50
SCORE_PER_LIFE = 500            # victory bonus per life left
SCORE_TIME_BONUS_MAX = 3000     # victory bonus for an instant win ...
SCORE_TIME_BONUS_DECAY = 15     # ... minus this many points per second played
MAX_ENEMIES = 6

# --------------------------------------------------------------------------- AI
REPLAN_EVERY = 1                # path brains replan every N moves
DANGER_ESCAPE_HORIZON = 12      # flee if our cell will burn within this many ticks
WANDER_PERSISTENCE = 0.75       # a wandering enemy keeps its direction with this probability

# Enemy roles (each still decides with its own algorithm)
SPRINTER_SIGHT = 6              # Manhattan distance at which the Sprinter notices the player
SPRINTER_MAX_NODES = 40         # short-sighted: tiny Greedy search budget
# Bomb awareness per enemy (ai/danger.py BombSense): an enemy only notices a bomb that is
# within "sight" tiles and explodes within "react" ticks; "chains" = foresees chain reactions;
# "range_bias" = misjudges blast ranges. Burning flames are always seen. This is what makes
# enemies killable: they chase you through a bomb's future blast and only react late.
# "miss_chance" = chance to misjudge a newly seen bomb's timer and only react "late_react"
# ticks before it explodes (rolled once per bomb, seeded).
BOMB_SENSE = {
    "sprinter":   {"react": 5,  "sight": 4, "chains": False, "range_bias": -1, "miss_chance": 0.5},
    "hunter":     {"react": 6,  "sight": 6, "chains": False, "range_bias": 0,  "miss_chance": 0.45},
    "strategist": {"react": 6,  "sight": 6, "chains": True,  "range_bias": 0,  "miss_chance": 0.45},
    "minimax":    {"react": 6,  "sight": 6, "chains": True,  "range_bias": 0,  "miss_chance": 0.45},
    "random":     {"react": 6,  "sight": 4, "chains": False, "range_bias": 0,  "miss_chance": 0.5},
}
BOMB_JUDGEMENT_MEMORY = 64      # forget judgements of long-gone bombs past this many
UNNOTICED_BOMB_TIMER = 10**6    # in an enemy's look-ahead, unnoticed bombs never go off
STRATEGIST_LEAD = 6             # how far ahead along the player's heading it looks for an intercept
STRATEGIST_CHASE_DIST = 3       # this close, it stops intercepting and goes straight for the player
MINIMAX_KEEP_DISTANCE = 4       # ambush: hover this many moves away ...
MINIMAX_AMBUSH_TRAP_WEIGHT = 3.0  # ... at the spot that cuts the player's escape routes most
MINIMAX_CHARGE_REACH = 10       # charge once the player can reach at most this many cells
MINIMAX_CHARGE_DIST = 2         # or once the player comes this close
DANGER_PENALTY = 1000           # A* step cost added for a cell that burns on arrival
SEARCH_MAX_NODES = 2000         # safety cap for any single path search

EXPECTIMAX_DEPTH = 4            # plies: enemy, player, enemy, player
EXPECTIMAX_TIME_BUDGET_MS = 30  # iterative deepening stops when this runs out
AI_TICK_BUDGET_MS = 30          # all budgeted (adversarial) brains together, per tick
AI_MIN_DECISION_MS = 3          # ... but each still gets at least this much (depth-2 search)
ENEMY_REST_TICKS = 2            # after choosing to stand still, think again only after this many ticks
PLAYER_FLEE_PROBABILITY = 0.6   # chance mass on moves that increase distance from the enemy
MINIMAX_DEPTH = 4

# Evaluation weights for adversarial search (heuristics.evaluate)
EVAL_CATCH_SCORE = 10_000.0
EVAL_DEATH_SCORE = -10_000.0
EVAL_DISTANCE_WEIGHT = 10.0
EVAL_UNREACHABLE_PENALTY = 30.0 # extra distance when the player cannot be reached
EVAL_DANGER_PENALTY = 500.0
EVAL_TRAP_WEIGHT = 1.0          # bonus per cell removed from the player's reachable area
EVAL_TRAP_DEPTH = 6             # how far (in moves) the player's reachable area is measured

# --------------------------------------------------------------------------- benchmark
BENCHMARK_MAX_TICKS = 600
BENCHMARK_SOFT_WALL_DENSITY = 0.3
BENCHMARK_STUCK_TICKS = 20
BOT_BOMB_DIST = 3               # bomber bot drops a bomb when an enemy is this close
BOT_BAIT_DIST = 1               # bomber bot waits outside its blast until an enemy is this close
BOT_DIG_COST = 4.0              # bomber bot: route cost of a brick wall it would have to bomb
BOT_ENGAGE_DIST = 2             # bomber bot stops this many tiles from its target
BOT_PERSISTENCE = 0.6           # scripted bot keeps its direction with this probability
BENCHMARK_KINDS = ["sprinter", "hunter", "strategist", "minimax"]
BENCHMARK_OUTPUT_DIR = "benchmark_results"

# --------------------------------------------------------------------------- headless mode
HEADLESS_DEFAULT_TICKS = 300

# --------------------------------------------------------------------------- rendering: layout
TILE_SIZE = 48                  # sprites are 16x16 pixel art scaled x3
HUD_WIDTH = 320
HUD_PADDING = 16
HUD_SECTION_GAP = 14
HUD_PLAYER_CARD_H = 76
HUD_ENEMY_CARD_H = 56
HUD_THUMB = 32
HUD_FOOTER_H = 30
HUD_LEGEND_ROW_H = 22
HUD_LEGEND_ICON = 18
HELP_CARD_W = 440
PAUSE_CARD_W = 320
PAUSE_ROW_H = 40
RESULT_CARD_W = 470
RESULT_CARD_H = 250
POPUP_MS = 900
MENU_CARD_W = 560
MENU_ROW_H = 36
KEY_CHIP_MIN_WIDTH = 24
UI_RADIUS = 10
CARD_ALPHA = 250
DEAD_ALPHA = 90
UI_FONT_NAMES = ["segoeui", "helveticaneue", "dejavusans", "arial"]
FONT_TINY = 12
FONT_SMALL = 14
FONT_BODY = 16
FONT_TITLE = 24
FONT_BANNER = 44
TEXT_CACHE_LIMIT = 600
FPS_REFRESH_MS = 500

# --------------------------------------------------------------------------- rendering: animation
MOVE_ANIM_FRACTION = 0.9        # a step animates over this fraction of the entity's move time
WALK_FRAME_MS = 110
PLAYER_BOB_PX = 2               # player rises this much on each step frame
IDLE_FRAME_MS = 420
WALK_LINGER_MS = 60             # keep the walk cycle briefly between consecutive steps
INVULN_BLINK_MS = 90
DEATH_FX_MS = 450
BOMB_WARNING_TICKS = 10         # bomb flashes red and its blast area is tinted in its last N ticks
BOMB_FLASH_MS = 110
BOMB_RADIUS = 0.34              # fraction of a tile
BOMB_PULSE_SCALES = [0.94, 0.97, 1.0, 1.03, 1.06]
BOMB_PULSE_SPEED = 0.006
FUSE_GLOW_SCALES = [0.7, 0.85, 1.0, 0.8]
FUSE_FLICKER_MS = 60
FLAME_WIDTH = 0.96              # flame beam width as a fraction of a tile
FLAME_GROW_TICKS = 0.3          # flames pop to full size within this many ticks
FLAME_FLICKER = 0.12            # how much the flame puffs wobble
FLAME_CENTER_SCALE = 1.6        # fireball size where the bomb was
FLAME_GLOW_RADIUS = 0.8
GLOW_LEVELS = 4                 # pre-rendered glow intensities
GLOW_STRENGTH = 0.55
SMALL_GLOW_STRENGTH = 0.35
WARNING_ALPHA = 70
WARNING_PULSE_SPEED = 0.012
POWERUP_SIZE = 0.62
POWERUP_BOB_PX = 3
POWERUP_BOB_SPEED = 0.005
ENTITY_SHADOW_ALPHA = 80
WALL_FRONT_FRACTION = 0.22      # bottom part of a wall drawn as its darker "front face"
WALL_SHADOW_FRACTION = 0.32
WALL_SHADOW_ALPHA = 70
FLOOR_VARIANTS = 3
FLOOR_SPECKLES = 14
BOARD_TEXTURE_SEED = 7
EFFECTS_SEED = 11

# --------------------------------------------------------------------------- rendering: particles
MAX_PARTICLES = 600
PARTICLE_DRAG = 0.96
EXPLOSION_SPARKS = 18
FLAME_SPARKS = 2
DEBRIS_PARTICLES = 10
DEATH_PARTICLES = 22
PICKUP_PARTICLES = 14
SHAKE_MS = 220
SHAKE_PER_BOMB = 3.0
SHAKE_MAX = 7.0

# --------------------------------------------------------------------------- rendering: colours
COLOR_OUTLINE = (22, 21, 32)
COLOR_FLOOR = (74, 134, 74)
COLOR_FLOOR_ALT = (68, 126, 69)
COLOR_HARD_TOP = (128, 134, 154)
COLOR_HARD_FRONT = (82, 86, 104)
COLOR_HARD_LIGHT = (168, 174, 194)
COLOR_SOFT_TOP = (150, 86, 52)
COLOR_SOFT_FRONT = (104, 56, 34)
COLOR_SOFT_BRICK = (190, 112, 64)
COLOR_BOMB = (38, 40, 62)
COLOR_BOMB_HOT = (190, 48, 52)
COLOR_BOMB_SHINE = (190, 200, 235)
COLOR_FUSE = (255, 210, 90)
COLOR_FUSE_CAP = (120, 124, 140)
COLOR_FUSE_ROPE = (170, 140, 100)
COLOR_FLAME_OUTER = (226, 58, 34)
COLOR_FLAME_MID = (255, 128, 36)
COLOR_FLAME_INNER = (255, 206, 72)
COLOR_FLAME_CORE = (255, 250, 222)
COLOR_GLOW = (255, 140, 40)
COLOR_FLASH = (255, 255, 255)
COLOR_PLAYER_PARTICLE = (64, 150, 255)
COLOR_BOLT = (255, 226, 80)
COLOR_HEART = (240, 72, 92)
COLOR_BOOT = (156, 96, 50)
COLOR_BOOT_LACE = (240, 220, 180)
BADGE_ICON_SCALE = 0.25          # icon size inside a power-up badge
LOCKED_ALPHA = 190              # how strongly a not-yet-collected ability chip is greyed out
COLOR_HEART_EMPTY = (70, 72, 90)
COLOR_HUD_BG = (24, 25, 36)
COLOR_PANEL = (34, 36, 52)
COLOR_PANEL_BORDER = (56, 59, 82)
COLOR_CHIP = (44, 47, 68)
COLOR_KEY_CHIP = (52, 55, 78)
COLOR_BAR_BG = (48, 50, 70)
COLOR_ROW = (42, 44, 64)
COLOR_ROW_ACTIVE = (60, 52, 40)
COLOR_ACCENT = (255, 196, 64)
COLOR_WARN = (255, 150, 60)
COLOR_TEXT = (236, 238, 245)
COLOR_TEXT_DIM = (150, 154, 176)
COLOR_WIN = (120, 230, 140)
COLOR_LOSE = (245, 96, 96)
COLOR_OVERLAY = (8, 8, 14, 150)
COLOR_MENU_SHADE = (12, 12, 20, 170)
COLOR_BADGE_RIM = (255, 255, 255)
COLOR_BADGE_ICON_BG = (250, 246, 236)
SPARK_COLORS = [(255, 220, 120), (255, 160, 60), (255, 250, 220)]
DEBRIS_COLORS = [(190, 112, 64), (150, 86, 52), (104, 56, 34)]
POWERUP_COLORS = {
    "bomb": (78, 96, 220),
    "range": (232, 100, 44),
    "speed": (40, 176, 160),
    "kick": (214, 160, 40),
}
ENEMY_COLORS = {
    "sprinter": (250, 210, 60),
    "hunter": (232, 72, 72),
    "strategist": (90, 140, 250),
    "minimax": (176, 100, 230),
}
ENEMY_DEFAULT_COLOR = (170, 172, 186)
MODE_LABELS = {
    "chase": "chasing", "wander": "wandering", "intercept": "cutting you off",
    "ambush": "lying in wait", "charge": "CHARGING", "escape": "escaping",
}
MODE_COLORS = {
    "chase": (245, 110, 110), "wander": (150, 154, 176), "intercept": (120, 170, 255),
    "ambush": (196, 140, 240), "charge": (255, 80, 80), "escape": (255, 150, 60),
}
ROLE_TAGS = {
    "sprinter": "fast, short-sighted", "hunter": "relentless tracker",
    "strategist": "cuts you off", "minimax": "waits in ambush",
}
BUBBLE_MS = 900
TOAST_MS = 1300
BUBBLE_POP_MS = 120
BUBBLE_SIZE = 22
COLOR_DANGER = (255, 40, 40)
DANGER_ALPHA = 80
EXPLORED_ALPHA = 60
PATH_WIDTH = 4

# --------------------------------------------------------------------------- audio
AUDIO_SAMPLE_RATE = 44100
AUDIO_BUFFER = 512
DEFAULT_MASTER_VOLUME = 0.8
DEFAULT_MUSIC_VOLUME = 0.55
DEFAULT_SFX_VOLUME = 0.8
VOLUME_STEP = 0.1
SETTINGS_FILE = "settings.json"  # saved next to main.py
SETTINGS_CARD_W = 460
SETTINGS_ROW_H = 46
SLIDER_W = 150
MUSIC_PEAK = 0.8
SFX_PEAK = 0.9
MUSIC_FADE_MS = 700
PAUSED_MUSIC_FACTOR = 0.35      # music ducks while paused
GAME_MUSIC_BPM = 132
MENU_MUSIC_BPM = 92
SFX_COOLDOWN_MS = {"explosion": 60, "crumble": 40, "alert": 150, "menu_move": 20}
