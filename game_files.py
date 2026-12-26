"""Where things are in Cult of the Lamb. The only file to change if an update moves them."""

GAME_FOLDER = "Cult of the Lamb"
EXECUTABLE = "Cult Of The Lamb.exe"
DATA = "Cult Of The Lamb_Data"
TEXT_FILE = f"{DATA}/resources.assets"
TEXT_OBJECT = "I2Languages"
CATALOG = f"{DATA}/StreamingAssets/aa/catalog.json"
BUNDLES = f"{DATA}/StreamingAssets/aa/StandaloneWindows64"
FONT_ASSET = "Chinese(Simplified)-NotoSansSC-Regular SDF"
FONT_FILE = "NotoSansSC-Regular"  # the complete font that the game ships next to its picture font

SOURCE_LANGUAGE, ENGLISH = "zh-CN", "en"

# Spoken lines, by the first part of a text's name
DIALOGUE = {"Conversation_NPC", "DeathCat", "FollowerInteractions", "QUOTE"}
LORE = {"Lore"}  # letters and tablets with several paragraphs
# FollowerNames: syllables the game joins into random names and stores in your save.
# FONTS: which font each language uses. Credits: names of people and companies.
NEVER = {"FollowerNames", "FONTS", "Credits", "REFS"}
NEVER_PREFIX = ("UI/Settings/Game/Languages/",)  # so you can always find your way back
