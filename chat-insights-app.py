"""
ChatInsights - AI Chat Export Analysis Tool
Copyright (C) 2025 Eden_Eldith (P.C. O'Brien) c:

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program. If not, see <https://www.gnu.org/licenses/>.
Version: 4.0
"""

import os
import sys
import json
import re
import threading
import hashlib
import tempfile
import subprocess
from pathlib import Path
from itertools import groupby
from typing import NamedTuple, Optional
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from datetime import datetime, timezone
from collections import Counter, deque
from contextlib import ExitStack
import shutil

# transliteration for Cyrillic names
translit_map = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'Yo',
    'Ж': 'Zh', 'З': 'Z', 'И': 'I', 'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M',
    'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U',
    'Ф': 'F', 'Х': 'Kh', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Щ': 'Shch',
    'Ъ': '', 'Ы': 'Y', 'Ь': '', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
}

def transliterate(text):
    """Convert Cyrillic to Latin."""
    result = []
    for char in text:
        result.append(translit_map.get(char, char))
    return ''.join(result)

def safe_filename_translit(title):
    """Convert title to safe ASCII filename."""
    # Сначала транслитерируем
    ascii_title = transliterate(title)
    # Затем заменяем все не-ASCII и проблемные символы
    safe = re.sub(r'[^a-zA-Z0-9_.\-]', '_', ascii_title)
    safe = re.sub(r'_+', '_', safe)  # схлопываем множественные подчеркивания
    safe = safe.strip('_.')
    if len(safe) > 120:
        safe = safe[:120]
    return safe if safe else "untitled"

"""
ChatInsights - AI Chat Analysis Tool
=======================================
A comprehensive tool for analyzing and extracting insights from AI chat conversations.
Supports ChatGPT, Claude, and Deepseek conversation exports.

Features:
- Auto-detection of platform (ChatGPT/Claude/Deepseek)
- Model identification in output headers
- Claude thinking block extraction
- Claude conversation summary extraction
- Deepseek reasoning chain extraction
- Concept tracking with Obsidian integration
- Training data generation for LLM fine-tuning

v3 Improvements by GitHub Copilot (Claude Opus 4.5):
- Added Claude thinking block extraction (content.type='thinking')
- Added Claude conversation summary extraction
- Added automatic model-slug headers to all output files
- Enhanced message processing for all platforms

Original application structure by Eden_Eldith(P.C O'Brien).
"""

# Global variables
OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "ChatInsights-v4")
CONFIG_FILE = os.path.join(OUTPUT_DIR, "config.json")
PROVIDER_NAMES = {"chatgpt": "ChatGPT", "claude": "Claude", "deepseek": "DeepSeek"}
NON_DIALOGUE_ROLES = {
    "thinking": "thinking", "analysis": "thinking", "tool_use": "tool_use",
    "function_call": "tool_use", "tool": "tool", "tool_result": "tool",
    "function": "tool", "attachment": "attachment", "file": "attachment",
}
# MAX_PATH less the terminating null. Windows counts UTF-16 code units.
WINDOWS_MAX_PATH = 259
# Concept matching reads each title plus evenly spaced windows of the dialogue.
# A concept must recur in WINDOW_MIN_HITS windows, so a passing mention does not
# link a conversation. Dialogue that fits in two windows needs only one mention.
WINDOW_CHARS = 1500
WINDOW_COUNT = 6
WINDOW_MIN_HITS = 2
EXCERPTS_FILE = "conversation_excerpts.jsonl"


def dialogue_windows(conversation, width=WINDOW_CHARS, count=WINDOW_COUNT):
    """Sample the dialogue, without thinking, tool, attachment or context blocks."""
    text = "\n\n".join(m["text"] for m in conversation["messages"] if m.get("kind", "text") == "text")
    if len(text) <= width * count:
        return [text[start:start + width] for start in range(0, max(len(text), 1), width)]
    # The first and last windows hold the opening and closing; the rest are spread between.
    step = (len(text) - width) / (count - 1)
    return [text[round(i * step):round(i * step) + width] for i in range(count)]


def _utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


def _truncate_utf16(text, units):
    # Ignoring decode errors drops half of a surrogate pair cut at the boundary.
    return text.encode("utf-16-le")[:units * 2].decode("utf-16-le", errors="ignore")


def export_files(sources):
    """Resolve overlapping file/folder selections before reading or writing any output."""
    paths = set()
    for source in sources:
        source = Path(source).resolve()
        if source.is_file():
            if source.name == "pruned.json" and source.with_name("conversation_titles.txt").is_file():
                continue
            paths.add(source)
            # DeepSeek's index describes sessions kept in neighbouring files.
            if source.name.lower() == "chat_session_index.json":
                sessions = source.parent / "chat_sessions"
                if sessions.is_dir():
                    paths.update(p.resolve() for p in sessions.iterdir() if p.is_file() and p.suffix.lower() == ".json")
        elif source.is_dir():
            def raise_walk_error(error):
                raise error

            for root, dirs, files in os.walk(source, onerror=raise_walk_error):
                # Skip the generated aggregate if a previous build sits inside a
                # source folder. Other JSONs alongside it may still be exports.
                if "conversation_titles.txt" in files and "pruned.json" in files:
                    files.remove("pruned.json")
                dirs[:] = [d for d in dirs if d != ".obsidian" and not d.startswith(".chatinsights-")]
                paths.update(Path(root, name).resolve() for name in files if name.lower().endswith(".json"))
        else:
            raise ValueError(f"Export source no longer exists: {source}")
    if not paths:
        raise ValueError("The selection contains no source export JSON files.")
    return sorted(paths)


def _write_title_header(index, provider=None):
    index.write("---\n")
    if provider:
        index.write(f"provider: {provider}\n")
    index.write("tags:\n  - help\n  - management\n  - memory\n  - support\n---\n\n")


class _BatchDataset:
    """Open outputs for one dataset in the batch staging directory."""

    def __init__(self, stack, directory, provider=None):
        directory.mkdir(parents=True, exist_ok=True)
        self.pruned = stack.enter_context((directory / "pruned.json").open("w", encoding="utf-8"))
        self.training = stack.enter_context((directory / "training_data.jsonl").open("w", encoding="utf-8"))
        self.titles = stack.enter_context((directory / "conversation_titles.txt").open("w+", encoding="utf-8"))
        self.pruned.write("{")
        self.first_month = True
        _write_title_header(self.titles, provider)
        self.title_start = self.titles.tell()
        self.title_count = 0

    def begin_month(self, relative_directory):
        if not self.first_month:
            self.pruned.write(",")
        self.pruned.write("\n" + json.dumps(relative_directory, ensure_ascii=False) + ":[")
        self.first_month = False

    def add_title(self, entry):
        self.title_count += 1
        self.titles.write(f"{self.title_count}. {entry}")


class StoredConversation(NamedTuple):
    created: str
    updated: str
    has_model: bool
    size: int
    offset: int
    rank_size: int
    message_kinds: Optional[dict] = None


class ClaudeTrainingTurn(NamedTuple):
    id: str
    parent_id: Optional[str]
    role: str
    text: str

class _ExportReader:
    """Read a JSON export one conversation at a time using the standard library."""

    CHUNK = 64 * 1024

    def __init__(self, stream):
        self.stream = stream
        self.buffer = ""
        self.pos = 0
        self.decoder = json.JSONDecoder()

    def peek(self):
        while True:
            while self.pos < len(self.buffer) and self.buffer[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.buffer):
                return self.buffer[self.pos]
            self.buffer = self.stream.read(self.CHUNK)
            self.pos = 0
            if not self.buffer:
                return ""

    def take(self, char):
        if self.peek() != char:
            raise ValueError(f"Expected {char!r} in JSON export")
        self.pos += 1

    def value(self):
        if not self.peek():
            raise ValueError("Unexpected end of JSON export")
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.pos)
            except json.JSONDecodeError:
                # A large conversation can span several reads. Grow geometrically
                # so a multi-megabyte record does not get re-decoded for each 64 KB.
                partial = self.buffer[self.pos:]
                chunk = self.stream.read(max(self.CHUNK, len(partial)))
                if not chunk:
                    raise
                self.buffer = partial + chunk
                self.pos = 0
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                # A token ending at the buffer boundary can still have more digits.
                if end == len(self.buffer) or self.buffer[end] in ".eE":
                    chunk = self.stream.read(self.CHUNK)
                    if chunk:
                        self.buffer = self.buffer[self.pos:] + chunk
                        self.pos = 0
                        continue
            self.pos = end
            return value

    def array_records(self):
        self.take("[")
        if self.peek() != "]":
            while True:
                item = self.value()
                if isinstance(item, dict):
                    yield item
                if self.peek() != ",":
                    break
                self.take(",")
        self.take("]")

    def records(self):
        if self.peek() == "[":
            yield from self.array_records()
        elif self.peek() == "{":
            # A single DeepSeek session and a wrapped array of conversations are
            # both objects. Look at the top-level fields to distinguish them.
            self.take("{")
            record = {}
            wrapped = False
            if self.peek() != "}":
                while True:
                    key = self.value()
                    if not isinstance(key, str):
                        raise ValueError("Expected a JSON object field name")
                    self.take(":")
                    if key == "conversations" and self.peek() == "[":
                        wrapped = True
                        yield from self.array_records()
                    else:
                        record[key] = self.value()
                    if self.peek() != ",":
                        break
                    self.take(",")
            self.take("}")
            if not wrapped:
                yield record
        else:
            self.value()
        if self.peek():
            raise ValueError("Extra data after JSON export")


def iter_export_records(path):
    """Yield dictionaries from flat arrays, wrapped arrays or a single session."""
    with open(path, encoding="utf-8-sig") as stream:
        yield from _ExportReader(stream).records()


def iter_pruned_entries(stream):
    """Stream (transcript directory, conversation) entries from a pruned file."""
    reader = _ExportReader(stream)
    reader.take("{")
    if reader.peek() != "}":
        while True:
            directory = reader.value()
            if not isinstance(directory, str):
                raise ValueError("Expected a transcript directory in pruned.json")
            reader.take(":")
            for conversation in reader.array_records():
                yield directory, conversation
            if reader.peek() != ",":
                break
            reader.take(",")
    reader.take("}")
    if reader.peek():
        raise ValueError("Extra data after pruned conversations")


def iter_pruned_conversations(stream):
    for _, conversation in iter_pruned_entries(stream):
        yield conversation


def _export_time(value):
    """Return an export timestamp in UTC, preserving fractional seconds."""
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return datetime.fromtimestamp(value, timezone.utc)
        if isinstance(value, str) and value.strip():
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    return None


# One editable concept per line, in the same format accepted by the tracker tab.
DEFAULT_CONCEPTS = r"""Mathematics: mathematics | mathematical | algebra | calculus | geometry | probability | number theory | graph theory | \b(?:theorems?|axioms?)\b | ~equation | ~equations | ~proof | ~proofs
Natural Sciences: biology | chemistry | physics | genetics | ecology | earth science | neuroscience | thermodynamics | climate science
Quantum Science: quantum | \bqubits?\b | quantum entanglement | superposition | decoherence | wave function
Astronomy and Space: astronomy | astrophysics | cosmology | spaceflight | space exploration | solar system | \b(?:galax(?:y|ies)|exoplanets?|spacecraft|telescopes?)\b
Materials Science: materials science | metallurgy | nanotechnology | graphene | semiconductors | polymers | composite materials | material properties
Engineering: engineering | mechanical design | civil engineering | electrical circuit | structural design | mechanical testing | \b(?:prototypes?|prototyping)\b
Blockchain: blockchain | cryptocurrency | cryptocurrencies | bitcoin | ethereum | smart contracts | distributed ledger | decentralised finance | decentralized finance
Cybersecurity: cybersecurity | phishing | malware | ransomware | encryption | authentication | authorisation | authorization | vulnerability management | security audit | data breach
Healthcare: healthcare | health care | medical | clinical | diagnosis | diagnoses | medication | public health | health services | patient care | rehabilitation
Agriculture: agriculture | agricultural | farming | horticulture | irrigation | crop rotation | crop yields | soil health | livestock
Social Sciences: sociology | anthropology | psychology | economics | political science | social policy | public opinion | social research
Linguistics: linguistics | phonetics | phonology | morphology | semantics | syntax analysis | language acquisition | dialect | etymology
Geography: geography | geographic | geographical | cartography | geospatial | topography | urban geography | geographic information systems
Finance: finance | financial | accounting | budgeting | taxation | tax return | interest rate | investment | financial statements | cash flow
Law: law | legal | legislation | litigation | jurisdiction | case law | contract law | copyright | intellectual property
Education: education | educational | teaching | curriculum | lesson planning | lesson plan | classroom | pedagogy | assessment criteria | student learning
History: ~history | historical | archaeology | archeology | ancient history | medieval | oral history | primary sources
Arts: visual arts | fine art | art history | illustration | sculpture | painting | drawing techniques | contemporary art | printmaking
Entertainment: entertainment | cinema | filmmaking | television | theatre | theater | film review | popular music | music festival
Philosophy: philosophy | philosophical | epistemology | metaphysics | ethics | moral philosophy | philosophy of science | philosophy of mind
Mental Health: mental health | mental wellbeing | psychotherapy | anxiety | depression | burnout | cognitive behavioural therapy | cognitive behavioral therapy
Neurodiversity: neurodiversity | neurodiverse | neurodivergence | neurodivergent | ADHD | autism | autistic | dyslexia | dyslexic | dyspraxia | dyscalculia | sensory processing | executive function
Data Analysis: data analysis | data analytics | data visualisation | data visualization | statistical analysis | descriptive statistics | regression analysis | hypothesis testing | exploratory data analysis
Communication: communication | correspondence | public speaking | presentation skills | meeting minutes | press release | stakeholder communication | email etiquette
Project Management: project management | project planning | project plan | risk register | work breakdown structure | project scope | project schedule | project milestone | resource allocation
Knowledge Management: knowledge management | knowledge base | knowledge graph | note taking | information architecture | personal knowledge management | document management | Obsidian
AI: AI | artificial intelligence | generative AI | LLM | LLMs | large language model | large language models | language model | AI assistant | AI assistants
Software Architecture: software architecture | software framework | application framework | design pattern | design patterns | microservice | microservices | distributed systems | dependency injection
Python: Python | Python scripting | Python package | Python interpreter | PyPI | pipenv | virtualenv
Cognitive Science: cognitive science | cognition | cognitive psychology | cognitive neuroscience | working memory | cognitive modelling | cognitive modeling
Optimization: \boptimi[sz](?:ation|er|ers|ing|e|ed)\b | objective function | gradient descent | linear programming | search algorithm | constraint solver
Servers and Infrastructure: web server | application server | server administration | system administration | load balancing | reverse proxy | virtual machine | network infrastructure
Gaming: \b(?:games?|gaming|gamers?|gameplay|videogames?|esports)\b | multiplayer | single-player | single player | \b(?:MMORPGs?|RPGs?|roguelikes?)\b | level design | game mechanics | turn-based strategy | downloadable content | speedrunning | matchmaking
Claude: Claude | Anthropic
ChatGPT: ChatGPT | OpenAI | GPT
DeepSeek: DeepSeek
Programming: programming | coding | source code | debugging | compiler | function signature | software library | JavaScript | TypeScript | \bC\+\+(?!\w)
Data Management: data management | database | databases | dataset | datasets | data governance | data quality | metadata | data warehouse | data engineering | SQL | JSON | CSV
Machine Learning: machine learning | deep learning | neural network | neural networks | fine-tuning | fine tuning | reinforcement learning | supervised learning | model training | model inference | embeddings
Software Development: software development | software engineering | version control | software release | code review | software testing | continuous integration | software deployment | Git
Privacy: privacy | data protection | personal data | consent management | data retention | anonymisation | anonymization | data minimisation | data minimization
Cloud Computing: cloud computing | cloud infrastructure | cloud storage | cloud deployment | serverless | cloud platform | Kubernetes | AWS | Azure"""


# Each family represents one subject cue, including its spelling or plural variants.
# Suggestions use only spellings observed in the selected scope's conversation titles.
CATEGORY_CUES = {
    "Accessibility": (r"screen readers?", r"assistive technology", r"keyboard navigation", r"alt text", r"web accessibility", r"colour contrast|color contrast"),
    "Audio Production": (r"audio mixing", r"audio recording", r"audio editing", r"sound design", r"microphones?", r"audio mastering"),
    "Cooking": (r"recipes?", r"baking", r"meal prep(?:aration)?", r"ingredients?", r"sourdough", r"cooking"),
    "Customer Service": (r"customer support", r"customer service", r"support tickets?", r"customer complaints?", r"customer satisfaction"),
    "Data Preparation": (r"data cleaning", r"data filtering", r"data preprocessing", r"data augmentation", r"deduplication", r"dataset preparation", r"data labell?ing"),
    "Design Research": (r"usability testing", r"user interviews?", r"user research", r"interaction design", r"user experience", r"wireframes?"),
    "Digital Preservation": (r"digital preservation", r"archival formats?", r"archive management", r"digital archiv(?:e|es|ing)", r"file format migration", r"backup strategies"),
    "Energy Systems": (r"renewable energy", r"solar panels?", r"wind turbines?", r"energy storage", r"battery storage", r"electricity grids?"),
    "Employment": (r"job applications?", r"job search", r"job interviews?", r"employment contracts?", r"salary negotiation", r"cover letters?"),
    "Fitness": (r"strength training", r"workout routines?", r"exercise plans?", r"cardio workouts?", r"weight training", r"running plans?"),
    "Gardening": (r"gardening", r"seedlings?", r"compost(?:ing)?", r"plant propagation", r"pruning", r"raised beds?"),
    "Housing": (r"mortgages?", r"rental agreements?", r"housing benefits?", r"tenanc(?:y|ies)", r"property tax", r"housing costs?"),
    "Information Retrieval": (r"search engines?", r"information retrieval", r"semantic search", r"full[- ]text search", r"vector search", r"search index(?:es)?"),
    "Language Learning": (r"language learning", r"vocabulary practice", r"pronunciation", r"language immersion", r"verb conjugation", r"grammar exercises?"),
    "Mobile Development": (r"mobile apps?", r"mobile development", r"android apps?", r"ios apps?", r"app stores?", r"mobile SDKs?"),
    "Networking": (r"DNS", r"subnets?", r"routers?", r"network latency", r"packet loss", r"IP addresses", r"TCP/IP"),
    "Photography": (r"photography", r"shutter speed", r"aperture", r"depth of field", r"focal lengths?", r"camera lenses"),
    "Publishing": (r"manuscripts?", r"peer reviews?", r"peer[- ]reviewed", r"preprints?", r"bibliograph(?:y|ies)", r"citations?", r"journal submissions?"),
    "Relational Databases": (r"PostgreSQL", r"SQLite", r"MySQL", r"relational databases?", r"database schema", r"SQL quer(?:y|ies)"),
    "Robotics": (r"robotics", r"robotic arms?", r"actuators?", r"servo motors?", r"inverse kinematics", r"robot navigation"),
    "Software Licensing": (r"software licen[cs](?:e|es|ing)", r"open[- ]source licen[cs](?:e|es|ing)", r"copyleft", r"GPL", r"permissive licen[cs]es?"),
    "Software Testing": (r"unit tests?", r"integration tests?", r"regression tests?", r"test coverage", r"test automation", r"test suites?"),
    "Transport": (r"public transit", r"public transport", r"railways?", r"cycling routes?", r"electric vehicles?", r"traffic congestion"),
    "Travel": (r"itinerar(?:y|ies)", r"hotel reservations?", r"flight bookings?", r"travel insurance", r"travel plans?", r"sightseeing"),
    "Web Development": (r"web development", r"frontend", r"backend", r"responsive design", r"web applications?", r"HTML", r"CSS"),
}

# Common title boilerplate carries little topical information on its own.
TITLE_STOPWORDS = frozenset("""
a about above after again against all also am an and any apart are around as ask at
available back be because been before being below best between both but by can can't
case changes check checking clarification clarify come comparison complete context could
create creating current day days details did different discuss discussion do does doing
done down during each either else end enough even every example examples explain
explained explaining explanation few find finding first following for former from full
further general get getting give given good got guide had has have having he help
helping her here hers herself him himself his how however i if improve improving in
including into intro introduction is issue issues it its itself just key know last
latest like look looking main make making many may me might more most much must my
myself need needed needs new next no nor now of off on once one only onto open or
other our ours ourselves out over overview own part parts plan please point points
previous problem process question questions quick really recent referring regarding
related reply report request requests response results review revising right same
second see several she should simple since so some something start step steps still
such summarise summarize summary take task than that the their theirs them themselves
then there therefore these they thing things this those through time title titled to
today together too topic two under understanding until up update updated updates
updating us usage use used user uses using various version versus very want was way
ways we well were what when where whether which while who whom why will with within
without work working would write writing year years yes yet you your yours yourself
yourselves untitled conversation conversations chat chats
""".split())


class ConceptPatterns(dict):
    """Compiled matchers together with the editable lines that produced them.

    Each value matches titles. ``body_patterns`` leaves out terms marked ``~``, which
    are too common in ordinary chat text, and is None when every term is marked.
    """
    def __init__(self):
        super().__init__()
        self.source_lines = {}
        self.body_patterns = {}


def concept_alternatives(expression):
    """Split at top-level pipes, preserving regex groups and character classes."""
    start = depth = 0
    escaped = in_class = False
    for index, char in enumerate(expression):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif in_class:
            in_class = char != "]"
        elif char == "[":
            in_class = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "|" and depth == 0:
            yield expression[start:index].strip()
            start = index + 1
    yield expression[start:].strip()


def compile_concepts(content, report_error=None):
    """Compile editable keyword lists and regular expressions for title matching."""
    concepts = ConceptPatterns()
    lines = content.strip().splitlines()
    if lines and lines[0] == "---" and "---" in lines[1:]:
        lines = lines[lines.index("---", 1) + 1:]
    for line in lines:
        name, _, expression = line.partition(":")
        name = name.strip()
        if not name or name.startswith("#") or not expression.strip():
            continue
        branches = []
        body_branches = []
        for term in concept_alternatives(expression):
            # A leading ~ marks a title-only term, such as "history" or "proof".
            title_only = term.startswith("~")
            term = term.removeprefix("~").strip()
            if not term:
                continue
            if re.fullmatch(r"[\w'-]+(?:\s+[\w'-]+)*", term):
                # Plain terms match whole words and allow variations in phrase spacing.
                words = (re.escape(word) for word in term.split())
                term = r"\b" + r"\s+".join(words) + r"\b"
            branches.append(term)
            if not title_only:
                body_branches.append(term)
        if branches:
            try:
                concepts[name] = re.compile("|".join(branches), re.IGNORECASE)
                concepts.body_patterns[name] = (
                    re.compile("|".join(body_branches), re.IGNORECASE) if body_branches else None)
                concepts.source_lines[name] = line
            except re.error as error:
                if report_error is None:
                    raise
                report_error(f"Invalid regex for {name}: {error}")
    return concepts


class ChatInsightsApp:
    def __init__(self, root):
        self.root = root
        self.busy = False
        self.root.title("ChatInsights v4 - ChatGPT, Claude & DeepSeek")
        self.root.geometry("900x760")
        self.root.minsize(800, 600)
        
        # Default configuration
        self.config = {
            "assistant_name": "Assistant",
            "user_name": "User",
            "system_name": "System",
            "output_dir": OUTPUT_DIR,
            "last_import_file": "",
            "themes": {
                "dark": {"bg": "#2e2e2e", "fg": "#ffffff", "button": "#3d3d3d", "highlight": "#4a86e8"},
                "light": {"bg": "#f0f0f0", "fg": "#333333", "button": "#e0e0e0", "highlight": "#4a86e8"}
            },
            "current_theme": "light",
            "last_platform": "auto"  # auto, chatgpt, claude, deepseek
        }
        self.load_config()
        
        # Create main frame
        self.main_frame = ttk.Frame(root, padding="10")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(self.main_frame, text="ChatInsights v4 uses a new vault layout",
                  font="TkHeadingFont").pack(anchor=tk.W, padx=5)
        ttk.Label(
            self.main_frame,
            text="Choose a new output folder outside your existing vault and earlier ChatInsights output.\n"
                 "To keep using the previous folder and filename layout, run Versions/chat-insights-app-V-3.1.py.",
            justify=tk.LEFT, wraplength=740,
        ).pack(anchor=tk.W, padx=5, pady=(2, 5))
        
        # Create notebook (tabs)
        self.notebook = ttk.Notebook(self.main_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Create tabs
        self.import_tab = ttk.Frame(self.notebook)
        self.concepts_tab = ttk.Frame(self.notebook)
        self.settings_tab = ttk.Frame(self.notebook)
        self.training_tab = ttk.Frame(self.notebook)
        
        self.notebook.add(self.import_tab, text="Import & Process")
        self.notebook.add(self.concepts_tab, text="Concept Tracker")
        self.notebook.add(self.training_tab, text="Training Data")
        self.notebook.add(self.settings_tab, text="Settings")
        
        # Create import tab
        self.create_import_tab()
        
        # Create concepts tab
        self.create_concepts_tab()
        
        # Create settings tab
        self.create_settings_tab()
        
        # Create training tab
        self.create_training_tab()
        
        # Status bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        self.status_bar = ttk.Label(root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
    
    def load_config(self):
        """Load configuration from file or create default"""
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    saved_config = json.load(f)
                    # Update config with saved values, keeping defaults for any missing keys
                    for key, value in saved_config.items():
                        self.config[key] = value
            
            # Ensure output directory exists
            os.makedirs(self.config["output_dir"], exist_ok=True)
        except Exception as e:
            print(f"Error loading config: {e}")
    
    def save_config(self):
        """Save current configuration to file"""
        try:
            os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4)
            return True
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save configuration: {e}")
            return False
    
    def create_import_tab(self):
        """Create import and process tab"""
        frame = ttk.Frame(self.import_tab)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # File selection
        file_frame = ttk.LabelFrame(frame, text="Chat exports · ChatGPT, Claude and DeepSeek")
        file_frame.pack(fill=tk.X, pady=5)
        file_buttons = ttk.Frame(file_frame)
        file_buttons.pack(fill=tk.X, padx=5, pady=4)
        ttk.Button(file_buttons, text="Add JSON Files…", command=self.browse_file).pack(side=tk.LEFT)
        ttk.Button(file_buttons, text="Add Folder…", command=self.browse_source_folder).pack(side=tk.LEFT, padx=5)
        ttk.Button(file_buttons, text="Remove Selected", command=self.remove_sources).pack(side=tk.LEFT)
        ttk.Label(file_buttons, text="Folders include subfolders.").pack(side=tk.RIGHT)

        file_list = ttk.Frame(file_frame)
        file_list.pack(fill=tk.X, padx=5, pady=2)
        self.source_list = tk.Listbox(file_list, height=4, selectmode=tk.EXTENDED, exportselection=False)
        scroll = ttk.Scrollbar(file_list, orient=tk.VERTICAL, command=self.source_list.yview)
        self.source_list.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.source_list.pack(fill=tk.X, expand=True)
        # refresh_source_controls returns this to auto unless exactly one file is selected.
        saved_platform = self.config.get("last_platform", "auto")
        if saved_platform not in ("auto", "chatgpt", "claude", "deepseek"):
            saved_platform = "auto"
        self.platform_var = tk.StringVar(value=saved_platform)
        platform_frame = ttk.Frame(file_frame)
        platform_frame.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(platform_frame, text="Provider (single file only)").pack(side=tk.LEFT)
        self.provider_box = ttk.Combobox(platform_frame, textvariable=self.platform_var, width=10,
                                         values=("auto", "chatgpt", "claude", "deepseek"), state="readonly")
        self.provider_box.pack(side=tk.LEFT, padx=5)
        self.source_count = ttk.Label(platform_frame)
        self.source_count.pack(side=tk.RIGHT)
        saved = self.config.get("import_sources", [self.config.get("last_import_file", "")])
        self.add_sources(path for path in saved if path and os.path.exists(path))
        
        # Processing options
        options_frame = ttk.LabelFrame(frame, text="Processing Options")
        options_frame.pack(fill=tk.X, pady=10)
        
        # Export path
        path_frame = ttk.Frame(options_frame)
        path_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(path_frame, text="Output Directory:").pack(side=tk.LEFT, padx=5)
        
        self.output_dir_var = tk.StringVar(value=self.config["output_dir"])
        output_dir_entry = ttk.Entry(path_frame, textvariable=self.output_dir_var, width=50)
        output_dir_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        browse_dir_btn = ttk.Button(path_frame, text="Browse", command=self.browse_output_dir)
        browse_dir_btn.pack(side=tk.RIGHT, padx=5)
        
        # Custom naming options
        names_frame = ttk.Frame(options_frame)
        names_frame.pack(fill=tk.X, padx=5, pady=5)
        
        # User name
        ttk.Label(names_frame, text="Your Name:").grid(row=0, column=0, padx=5, pady=2, sticky=tk.W)
        self.user_name_var = tk.StringVar(value=self.config["user_name"])
        ttk.Entry(names_frame, textvariable=self.user_name_var, width=20).grid(row=0, column=1, padx=5, pady=2)
        
        # Assistant name
        ttk.Label(names_frame, text="Assistant Name:").grid(row=0, column=2, padx=5, pady=2, sticky=tk.W)
        self.assistant_name_var = tk.StringVar(value=self.config["assistant_name"])
        ttk.Entry(names_frame, textvariable=self.assistant_name_var, width=20).grid(row=0, column=3, padx=5, pady=2)
        
        # System name
        ttk.Label(names_frame, text="System Name:").grid(row=1, column=0, padx=5, pady=2, sticky=tk.W)
        self.system_name_var = tk.StringVar(value=self.config["system_name"])
        ttk.Entry(names_frame, textvariable=self.system_name_var, width=20).grid(row=1, column=1, padx=5, pady=2)
        
        # Action buttons
        buttons_frame = ttk.Frame(frame)
        buttons_frame.pack(fill=tk.X, pady=10)
        
        self.analyze_btn = ttk.Button(buttons_frame, text="Build Obsidian Vault", command=self.process_and_analyze)
        self.analyze_btn.pack(side=tk.LEFT, padx=5)
        self.process_btn = ttk.Button(buttons_frame, text="Export Data Only", command=self.process_export)
        self.process_btn.pack(side=tk.LEFT, padx=5)
        
        # Log output
        log_frame = ttk.LabelFrame(frame, text="Process Log")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Results section
        results_frame = ttk.LabelFrame(frame, text="Results")
        results_frame.pack(fill=tk.X, pady=10)
        
        self.result_text = ttk.Label(results_frame, text="No processing has been done yet", wraplength=600)
        self.result_text.pack(padx=10, pady=10)
        
        self.open_output_btn = ttk.Button(results_frame, text="Open Output Folder", command=self.open_output)
        self.open_output_btn.pack(side=tk.LEFT, padx=5, pady=5)
        self.open_output_btn.config(state=tk.DISABLED)
        self.import_vault_btn = ttk.Button(results_frame, text="Open Obsidian Vault", command=self.open_obsidian, state=tk.DISABLED)
        self.import_vault_btn.pack(side=tk.LEFT, padx=5, pady=5)
    
    def detect_platform(self, data):
        """Identify conversation payloads by their structure, including single sessions."""
        if isinstance(data, list):
            for record in data:
                platform = self.detect_platform(record)
                if platform != "unknown":
                    return platform
            return "unknown"
        if not isinstance(data, dict):
            return "unknown"
        if isinstance(data.get("conversations"), list):
            return self.detect_platform(data["conversations"])
        if isinstance(data.get("chat_messages"), (dict, list)):
            return "claude"

        mapping = data.get("mapping")
        if isinstance(mapping, dict):
            if "inserted_at" in data:
                return "deepseek"
            if "current_node" in data or "conversation_id" in data:
                return "chatgpt"
            for node in mapping.values():
                message = node.get("message") if isinstance(node, dict) else None
                if isinstance(message, dict) and "fragments" in message:
                    return "deepseek"
                if isinstance(message, dict) and "author" in message and "content" in message:
                    return "chatgpt"

        messages = data.get("messages")
        if isinstance(messages, list):
            if "current_message_id" in data or any(
                isinstance(message, dict) and "fragments" in message for message in messages
            ):
                return "deepseek"
        if "uuid" in data and any(
            key in data for key in ("messages", "message_history", "history", "chat")
        ):
            return "claude"
        return "unknown"

    def normalize_conversation(self, platform, raw):
        """Extract the shared fields used for sorting, transcript and training exports."""
        if platform == "chatgpt":
            created = _export_time(raw.get("create_time"))
            updated = _export_time(raw.get("update_time"))
            prompt_order = []
            messages = self.get_chatgpt_messages(raw, prompt_order)
            model = self.get_chatgpt_model_slug(raw)
            title = raw.get("title")
        elif platform == "claude":
            created = _export_time(raw.get("created_at"))
            updated = _export_time(raw.get("updated_at"))
            turns = []
            messages = self.get_claude_messages(raw, turns)
            model = raw.get("model") or "Claude"
            title = raw.get("name")
        elif platform == "deepseek":
            created = _export_time(raw.get("inserted_at"))
            updated = _export_time(raw.get("updated_at"))
            turns = []
            messages = self.get_deepseek_messages(raw, turns)
            model = self.get_deepseek_model(raw)
            title = raw.get("title")
        else:
            return None

        summary = raw.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            summary = ""
        if (not messages and not summary) or (created is None and updated is None):
            return None
        if not title and messages:
            first_message = next(
                (message for message in messages if message["author"] == self.config["user_name"]),
                messages[0],
            )
            first_text = first_message["text"].strip()
            if first_message.get("kind") == "attachment":
                first_text = first_text.splitlines()[0]
            title = first_text[:50] + ("..." if len(first_text) > 50 else "")
        conversation = {
            "title": " ".join(str(title or "Untitled").splitlines()).strip() or "Untitled",
            "create_time": (created or updated).isoformat(timespec="microseconds"),
            "update_time": (updated or created).isoformat(timespec="microseconds"),
            "model": model,
            "messages": messages,
        }
        if summary or platform == "claude":
            conversation["summary"] = summary
        if platform in ("claude", "deepseek"):
            conversation["turns"] = turns
        if platform == "chatgpt":
            conversation["_source_prompts"] = prompt_order
        return conversation
    
    def create_concepts_tab(self):
        """Create concept tracking tab"""
        frame = ttk.Frame(self.concepts_tab)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Info section
        info_frame = ttk.LabelFrame(frame, text="Concept Tracker")
        info_frame.pack(fill=tk.X, pady=10)
        
        info_text = (
            "The tracker matches these patterns against each conversation's title and six "
            "1,500-character windows spread across its dialogue. In the dialogue, a concept must "
            "appear in at least two windows, or once in a short chat. Start a word with ~ to match "
            "it in titles only, for words that are common in ordinary chat, such as ~history. "
            "Open Concepts-MOC.md "
            "in your vault for the combined results, or choose a provider from that index to see "
            "its concept notes and dashboard.\n\n"
            "To try the suggestions for a collection, copy the proposed tracker from its "
            "Recurring-Terms.md into the editor below, then run the tracker again."
        )
        
        info_label = ttk.Label(info_frame, text=info_text, wraplength=600, justify=tk.LEFT)
        info_label.pack(padx=10, pady=10)
        
        # Core concepts
        concepts_frame = ttk.LabelFrame(frame, text="Core Concepts to Track")
        concepts_frame.pack(fill=tk.X, pady=10)
        
        self.concepts_text = scrolledtext.ScrolledText(concepts_frame, height=10)
        self.concepts_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.concepts_text.insert(tk.END, DEFAULT_CONCEPTS.strip())
        
        # Run tracker button
        buttons_frame = ttk.Frame(frame)
        buttons_frame.pack(fill=tk.X, pady=10)
        
        self.run_tracker_btn = ttk.Button(buttons_frame, text="Run Concept Tracker", command=self.run_concept_tracker)
        self.run_tracker_btn.pack(side=tk.LEFT, padx=5)
        
        # Stats frame
        self.stats_frame = ttk.LabelFrame(frame, text="Concept Statistics")
        self.stats_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        
        self.stats_text = scrolledtext.ScrolledText(self.stats_frame, height=10)
        self.stats_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Open Obsidian folder button
        self.open_obsidian_btn = ttk.Button(frame, text="Open Obsidian Vault", command=self.open_obsidian)
        self.open_obsidian_btn.pack(pady=5)
        self.open_obsidian_btn.config(state=tk.DISABLED)
    
    def create_training_tab(self):
        """Create training data tab"""
        frame = ttk.Frame(self.training_tab)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Info section
        info_frame = ttk.LabelFrame(frame, text="Training Data Generation")
        info_frame.pack(fill=tk.X, pady=10)
        
        info_text = ("Export user instructions and assistant responses for one provider or the whole collection. "
                     "Mixed imports also include a ready-made training_data.jsonl in each provider’s data folder.")
        
        info_label = ttk.Label(info_frame, text=info_text, wraplength=600, justify=tk.LEFT)
        info_label.pack(padx=10, pady=10)
        
        # Options
        options_frame = ttk.LabelFrame(frame, text="Training Data Options")
        options_frame.pack(fill=tk.X, pady=10)

        provider_frame = ttk.Frame(options_frame)
        provider_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(provider_frame, text="Conversations from").pack(side=tk.LEFT, padx=5)
        self.training_provider_var = tk.StringVar(value="All providers")
        ttk.Combobox(provider_frame, textvariable=self.training_provider_var, state="readonly",
                     values=("All providers", *PROVIDER_NAMES.values()), width=15).pack(side=tk.LEFT, padx=5)
        
        # Minimum conversation length
        min_len_frame = ttk.Frame(options_frame)
        min_len_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(min_len_frame, text="Minimum instruction length (characters):").pack(side=tk.LEFT, padx=5)
        
        self.min_length_var = tk.IntVar(value=10)
        ttk.Spinbox(min_len_frame, from_=1, to=100, textvariable=self.min_length_var, width=5).pack(side=tk.LEFT, padx=5)
        
        # Format selection
        format_frame = ttk.Frame(options_frame)
        format_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(format_frame, text="Export format:").pack(side=tk.LEFT, padx=5)
        
        self.format_var = tk.StringVar(value="jsonl")
        ttk.Radiobutton(format_frame, text="JSONL (for fine-tuning)", variable=self.format_var, value="jsonl").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(format_frame, text="CSV", variable=self.format_var, value="csv").pack(side=tk.LEFT, padx=5)
        
        # Action buttons
        buttons_frame = ttk.Frame(frame)
        buttons_frame.pack(fill=tk.X, pady=10)
        
        self.generate_btn = ttk.Button(buttons_frame, text="Generate Training Data", command=self.generate_training_data)
        self.generate_btn.pack(side=tk.LEFT, padx=5)
        
        # Preview frame
        preview_frame = ttk.LabelFrame(frame, text="Training Data Preview")
        preview_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        
        self.preview_text = scrolledtext.ScrolledText(preview_frame)
        self.preview_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
    
    def create_settings_tab(self):
        """Create settings tab"""
        frame = ttk.Frame(self.settings_tab)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Theme settings
        theme_frame = ttk.LabelFrame(frame, text="Theme")
        theme_frame.pack(fill=tk.X, pady=10)
        
        self.theme_var = tk.StringVar(value=self.config["current_theme"])
        ttk.Radiobutton(theme_frame, text="Light", variable=self.theme_var, value="light", command=self.apply_theme).pack(side=tk.LEFT, padx=20, pady=10)
        ttk.Radiobutton(theme_frame, text="Dark", variable=self.theme_var, value="dark", command=self.apply_theme).pack(side=tk.LEFT, padx=20, pady=10)
        
        # Default path settings
        path_frame = ttk.LabelFrame(frame, text="Default Paths")
        path_frame.pack(fill=tk.X, pady=10)
        
        ttk.Label(path_frame, text="Default Output Folder:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        
        ttk.Entry(path_frame, textvariable=self.output_dir_var, width=50).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)
        
        ttk.Button(path_frame, text="Browse", command=self.browse_output_dir).grid(row=0, column=2, padx=5, pady=5)
        
        # Action buttons
        buttons_frame = ttk.Frame(frame)
        buttons_frame.pack(fill=tk.X, pady=20)
        
        ttk.Button(buttons_frame, text="Save Settings", command=self.save_settings).pack(side=tk.LEFT, padx=5)
        ttk.Button(buttons_frame, text="Reset to Defaults", command=self.reset_settings).pack(side=tk.LEFT, padx=5)
        
        # About section
        about_frame = ttk.LabelFrame(frame, text="About ChatInsights")
        about_frame.pack(fill=tk.X, pady=10)
        
        about_text = """
ChatInsights v4.0
A tool for analyzing and extracting insights from your AI chat conversations.

Now supports ChatGPT, Claude, and Deepseek conversation exports!

This application combines the functionality of:
- AI chat export processor (converting JSON to readable text files)
- The Concept Tracker (analyzing topics and their evolution)
- Training data generator (creating instruction-response pairs for LLM fine-tuning)

Features:
- Auto-detection of ChatGPT vs Claude vs Deepseek exports
- Universal conversation processing
- Cross-platform concept tracking
- Training data generation from multiple AI assistants
- Deepseek thinking/response fragment support
- Claude thinking block extraction
- Claude conversation summary extraction
- Automatic model identification in output headers

v3 Improvements by GitHub Copilot (Claude Opus 4.5)
v4 Improvements by OpenAI Codex (GPT-6.2 Astra)
        """
        
        about_label = ttk.Label(about_frame, text=about_text, wraplength=600, justify=tk.LEFT)
        about_label.pack(padx=10, pady=10)

    def add_sources(self, paths):
        existing = {Path(p) for p in self.source_list.get(0, tk.END)}
        for path in paths:
            path = Path(path).resolve()
            if path not in existing:
                self.source_list.insert(tk.END, str(path))
                existing.add(path)
        self.refresh_source_controls()

    def refresh_source_controls(self):
        paths = self.source_list.get(0, tk.END)
        single_file = len(paths) == 1 and Path(paths[0]).is_file()
        if not single_file:
            self.platform_var.set("auto")
        self.provider_box.configure(state="readonly" if single_file else tk.DISABLED)
        self.source_count.configure(text=f"{len(paths)} source{'s' if len(paths) != 1 else ''} selected")

    def browse_file(self):
        paths = filedialog.askopenfilenames(
            title="Add chat export files", filetypes=(("JSON files", "*.json"),)
        )
        self.add_sources(paths)

    def browse_source_folder(self):
        path = filedialog.askdirectory(title="Add an export folder and its subfolders")
        if path:
            self.add_sources([path])

    def remove_sources(self):
        for index in reversed(self.source_list.curselection()):
            self.source_list.delete(index)
        self.refresh_source_controls()

    def browse_output_dir(self):
        """Open directory dialog to select output location"""
        if self.busy:
            return
        directory = filedialog.askdirectory(title="Choose a new output folder for ChatInsights v4")
        if directory:
            self.output_dir_var.set(directory)
            self.config["output_dir"] = directory
            self.save_config()
    
    def log(self, message):
        if threading.current_thread() is not threading.main_thread():
            self.root.after(0, self.log, message)
            return
        self.log_text.insert(tk.END, f"{message}\n")
        self.log_text.see(tk.END)

    def run_job(self, label, work, finished):
        """Keep long-running work off Tk's event loop and report completion once."""
        if self.busy:
            return
        self.busy = True
        for button in (self.process_btn, self.analyze_btn, self.run_tracker_btn, self.generate_btn):
            button.configure(state=tk.DISABLED)
        self.notebook.tab(self.settings_tab, state="disabled")
        self.status_var.set(label)

        def complete(result, error):
            self.busy = False
            for button in (self.process_btn, self.analyze_btn, self.run_tracker_btn, self.generate_btn):
                button.configure(state=tk.NORMAL)
            self.notebook.tab(self.settings_tab, state="normal")
            if error:
                self.log(error)
                self.status_var.set("Processing failed")
                messagebox.showerror("ChatInsights", error)
                return
            finished(result)

        def worker():
            try:
                result = work()
            except Exception as exc:
                self.root.after(0, complete, None, str(exc) or type(exc).__name__)
            else:
                self.root.after(0, complete, result, None)

        threading.Thread(target=worker, daemon=True).start()

    def process_export(self):
        self.start_import(build_vault=False)

    def process_and_analyze(self):
        self.start_import(build_vault=True)

    def start_import(self, build_vault):
        sources = list(self.source_list.get(0, tk.END))
        output = self.output_dir_var.get().strip()
        if not sources or not output:
            messagebox.showerror("ChatInsights", "Select at least one export file or folder and an output directory.")
            return
        output = str(Path(output).expanduser().resolve())
        platform = self.platform_var.get()
        self.config.update(output_dir=output, import_sources=sources, user_name=self.user_name_var.get(),
                           assistant_name=self.assistant_name_var.get(), system_name=self.system_name_var.get(),
                           last_platform=platform)
        self.save_config()
        concepts = self.parse_concept_regex(self.concepts_text.get("1.0", tk.END)) if build_vault else None
        self.run_job(
            "Building vault…" if build_vault else "Exporting data…",
            lambda: self.build_export(sources, output, build_vault, concepts or None, platform),
            lambda result: self.import_finished(result, output),
        )

    def build_export(self, sources, output_dir, build_vault=True, concepts=None, platform="auto"):
        """Build one complete batch on disk, then publish the finished directories."""
        output = Path(output_dir).resolve()
        paths = export_files(sources)
        selected = {Path(source).resolve() for source in sources if Path(source).is_file()}
        if len(paths) != 1:
            platform = "auto"
        output.mkdir(parents=True, exist_ok=True)
        self.log(f"Reading {len(paths)} JSON files…")
        with tempfile.TemporaryDirectory(dir=output, prefix=".chatinsights-") as staging:
            stage = Path(staging)
            data = stage / "data"
            data.mkdir()
            with tempfile.TemporaryFile(dir=stage) as spool:
                records, counts = self.read_batch(paths, platform, spool, selected)
                if not records:
                    raise ValueError("No conversations with readable content and dates were found in the selected JSON files.")
                self.log(f"Writing {len(records)} conversations…")
                titles_file, pairs = self.write_batch(records, spool, data)
            stats = None
            if build_vault:
                stats = self.analyze_vault(titles_file, stage / "Obsidian" / "Concepts", concepts)
            destination = self.publish_export(stage, output)
        return dict(counts, conversations=len(records), pairs=pairs, stats=stats, output=str(destination))

    def read_batch(self, paths, platform, spool, selected=()):
        records = {}
        # Some split ChatGPT exports omit recipients and channels. Older snapshots
        # can identify the same message as a tool call even on a different branch.
        known_kinds = {}
        duplicates = unreadable = sidecars = 0
        for index, path in enumerate(paths, 1):
            recognized = False
            if index == 1 or index % 50 == 0 or path.stat().st_size >= 16 * 1024**2:
                self.log(f"Reading {index}/{len(paths)} · {path.name}")
            try:
                for raw in iter_export_records(path):
                    provider = self.detect_platform(raw) if platform == "auto" else platform
                    if provider == "unknown":
                        continue
                    recognized = True
                    source_id = raw.get("conversation_id") or raw.get("uuid") or raw.get("id")
                    if provider == "chatgpt" and source_id:
                        marks = self.chatgpt_message_kinds(raw)
                        if marks:
                            known_kinds.setdefault((provider, str(source_id)), {}).update(marks)
                    conv = self.normalize_conversation(provider, raw)
                    if conv is None:
                        unreadable += 1
                        continue
                    conv["provider"] = provider
                    blob = json.dumps(conv, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    key = (provider, str(source_id) if source_id else hashlib.sha256(blob).hexdigest())
                    # When snapshots share an update time, prefer the identified model,
                    # then the more complete transcript. Sorted input paths break ties.
                    has_model = str(conv["model"]).casefold() != provider
                    rank_size = len(blob)
                    if provider in ("chatgpt", "deepseek"):
                        # New block classifications and native IDs are metadata, not
                        # additional transcript content. Keep the previous tie-break.
                        transcript = {k: v for k, v in conv.items() if k not in ("turns", "_source_prompts")}
                        transcript["messages"] = [{"author": m["author"], "text": m["text"]} for m in conv["messages"]]
                        rank_size = len(json.dumps(transcript, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                    current = StoredConversation(conv["create_time"], conv["update_time"], has_model, len(blob), spool.tell(), rank_size)
                    previous = records.get(key)
                    if previous is not None:
                        duplicates += 1
                        if (previous.updated, previous.has_model, previous.rank_size) >= (current.updated, current.has_model, current.rank_size):
                            continue
                    spool.write(blob)
                    records[key] = current
            except ValueError as exc:
                # Folder imports pick up every JSON, including settings files with
                # comments or other encodings. Skip a file that fails before it yields
                # any conversation, unless it was selected on its own.
                if recognized or path in selected:
                    raise ValueError(f"Could not read {path}: {exc}") from exc
                self.log(f"Skipped {path}: not a readable JSON export ({exc})")
            except OSError as exc:
                raise ValueError(f"Could not read {path}: {exc}") from exc
            if not recognized:
                sidecars += 1
        for key, kinds in known_kinds.items():
            if key in records:
                records[key] = records[key]._replace(message_kinds=kinds)
        providers = dict(Counter(provider for provider, _ in records))
        return records, dict(providers=providers, duplicates=duplicates, skipped_files=sidecars, skipped_chats=unreadable)

    def write_batch(self, records, spool, data):
        """Stream a single read of each selected conversation into all of its outputs."""
        ordered = sorted(records, key=lambda key: (key[0], records[key].created, key[1]))
        providers = {key[0] for key in records}
        month_counts = Counter((key[0], records[key].created[:7]) for key in ordered)
        mixed = len(providers) > 1
        pair_count = 0
        with ExitStack() as stack:
            single = PROVIDER_NAMES[next(iter(providers))] if len(providers) == 1 else None
            combined = _BatchDataset(stack, data, single)
            excerpts = stack.enter_context((data / EXCERPTS_FILE).open("w", encoding="utf-8"))
            scoped = {}
            if mixed:
                for provider in sorted(providers):
                    name = PROVIDER_NAMES[provider]
                    scoped[provider] = _BatchDataset(stack, data / name, name)
            groups = groupby(ordered, key=lambda key: (key[0], records[key].created[:7]))
            for (provider, month), group in groups:
                local = scoped.get(provider, combined)
                outputs = (combined, local) if mixed else (combined,)
                sequence_width = max(4, len(str(month_counts[provider, month])))
                for sequence, key in enumerate(group, 1):
                    stored = records[key]
                    spool.seek(stored.offset)
                    conv = json.loads(spool.read(stored.size))
                    if provider == "chatgpt":
                        self.reconcile_chatgpt_kinds(conv, stored.message_kinds)
                    relative = self.write_conversation(data, provider, conv, sequence, mixed, sequence_width)
                    excerpts.write(json.dumps({"path": relative, "windows": dialogue_windows(conv)},
                                              ensure_ascii=False) + "\n")
                    local_path = relative.partition("/")[2] if mixed else relative
                    local.add_title(f"{local_path}\t{json.dumps(conv['title'], ensure_ascii=False)}\n")
                    if sequence == 1:
                        combined.begin_month(relative.rsplit("/", 1)[0])
                        if mixed:
                            local.begin_month(local_path.rsplit("/", 1)[0])
                    row = json.dumps(conv, ensure_ascii=False)
                    for output in outputs:
                        if sequence > 1:
                            output.pruned.write(",")
                        output.pruned.write(row)
                    for pair in self.iter_training_pairs(conv, 10):
                        line = json.dumps(pair, ensure_ascii=False) + "\n"
                        for output in outputs:
                            output.training.write(line)
                        pair_count += 1
                for output in outputs:
                    output.pruned.write("]")
            for output in (combined, *scoped.values()):
                output.pruned.write("\n}\n")

            if mixed:
                # Local title indexes are already sorted by exact creation time and ID.
                # Merge their lines using the spool metadata to preserve subsecond order
                # across providers without retaining titles or re-reading conversations.
                for local in scoped.values():
                    local.titles.seek(local.title_start)
                ordered.sort(key=lambda key: (records[key].created, key))
                for provider, _ in ordered:
                    entry = scoped[provider].titles.readline().partition(". ")[2]
                    combined.add_title(f"{PROVIDER_NAMES[provider]}/{entry}")
        return str(data / "conversation_titles.txt"), pair_count

    def write_provider_data(self, source_data, destination_data):
        """Split an already-generated mixed export; fresh imports use write_batch."""
        source_data = Path(source_data)
        destination_data = Path(destination_data)
        index = self.ConceptTracker.process_conversation_file(source_data / "conversation_titles.txt")
        titles = {}
        for item in index:
            name, _, transcript = item["filename"].partition("/")
            if name not in PROVIDER_NAMES.values() or not transcript:
                raise ValueError("Splitting data requires a mixed export with provider-labelled transcript paths.")
            titles.setdefault(name, []).append((transcript, item["title"]))

        counts = Counter()
        with ExitStack() as stack:
            streams = {}
            for name in titles:
                folder = destination_data / name
                folder.mkdir(parents=True, exist_ok=True)
                pruned = stack.enter_context((folder / "pruned.json").open("w", encoding="utf-8"))
                training = stack.enter_context((folder / "training_data.jsonl").open("w", encoding="utf-8"))
                pruned.write("{")
                streams[name] = pruned, training
            source = stack.enter_context((source_data / "pruned.json").open(encoding="utf-8"))
            for directory, group in groupby(iter_pruned_entries(source), key=lambda entry: entry[0]):
                name, _, month = directory.replace("\\", "/").partition("/")
                if name not in streams or not month:
                    raise ValueError("The transcript index and pruned.json have different provider directories.")
                pruned, training = streams[name]
                if counts[name]:
                    pruned.write(",")
                pruned.write("\n" + json.dumps(month, ensure_ascii=False) + ":[")
                for i, (_, conv) in enumerate(group):
                    if (conv.get("provider") or name).casefold() != name.casefold():
                        raise ValueError(f"Conversation provider does not match its {name} directory.")
                    if i:
                        pruned.write(",")
                    pruned.write(json.dumps(conv, ensure_ascii=False))
                    for pair in self.iter_training_pairs(conv, 10):
                        training.write(json.dumps(pair, ensure_ascii=False) + "\n")
                    counts[name] += 1
                pruned.write("]")
            for name, (pruned, _) in streams.items():
                if counts[name] != len(titles[name]):
                    raise ValueError(f"The {name} transcript index and pruned.json have different conversation counts.")
                pruned.write("\n}\n")
                self.generate_conversation_titles(destination_data / name, titles[name], provider=name)
        return dict(counts)

    @staticmethod
    def publish_export(stage, output):
        # A vault may already contain hand-edited notes or an older ChatInsights layout.
        # A subsequent complete build gets its own folder beside the previous results.
        destination = output
        if (output / "data").exists() or (output / "Obsidian").exists():
            number = 2
            while True:
                destination = output / f"ChatInsights {number}"
                try:
                    destination.mkdir()
                    break
                except FileExistsError:
                    number += 1
        published = []
        try:
            for folder in stage.iterdir():
                target = destination / folder.name
                folder.rename(target)
                published.append(target)
        except OSError:
            for target in reversed(published):
                target.rename(stage / target.name)
            if destination != output:
                destination.rmdir()
            raise
        return destination

    def import_finished(self, result, selected_output):
        self.config["last_result_dir"] = result["output"]
        self.config["last_result_parent"] = selected_output
        self.save_config()
        counts = ", ".join(f"{PROVIDER_NAMES[p]} {n:,}" for p, n in sorted(result["providers"].items()))
        label = "Vault built" if result["stats"] is not None else "Data exported"
        self.result_text.configure(text=f"{label} · {counts} · {result['pairs']:,} training pairs\n{result['output']}")
        self.log(f"{result['duplicates']:,} overlapping records merged. "
                 f"Skipped {result['skipped_files']:,} files without chats and "
                 f"{result['skipped_chats']:,} chats without readable content or dates.")
        self.log(f"{label} in {result['output']}")
        self.open_output_btn.configure(state=tk.NORMAL)
        vault_state = tk.NORMAL if result["stats"] is not None else tk.DISABLED
        self.import_vault_btn.configure(state=vault_state)
        self.open_obsidian_btn.configure(state=vault_state)
        if result["stats"] is not None:
            self.show_stats(result["stats"])
        self.status_var.set(label)

    def parse_concept_regex(self, content):
        return compile_concepts(content, self.log)
    
    def result_directory(self):
        # Browse and Save Settings store the folder as typed or picked, for example
        # with forward slashes on Windows. Compare resolved paths, not strings.
        output = Path(self.config["output_dir"]).expanduser().resolve()
        parent = self.config.get("last_result_parent")
        if parent and self.config.get("last_result_dir") and Path(parent).expanduser().resolve() == output:
            return Path(self.config["last_result_dir"])
        return output

    def analyze_vault(self, titles_file, vault, concepts):
        self.log("Building concept notes and conversation links…")
        tracker = self.ConceptTracker(concepts)
        entries = tracker.process_conversation_file(titles_file)
        data = Path(titles_file).parent
        if tracker.match_excerpts(entries, data / EXCERPTS_FILE):
            self.log(f"Matched concepts in titles and across {WINDOW_COUNT} windows of each conversation.")
        else:
            self.log("This build has no conversation excerpts, so concepts match titles only. "
                     "Rebuild the vault to match conversation text too.")
        self.copy_conversations_to_obsidian(data, vault, entries)
        summary_count = self.write_claude_summaries(data, vault, entries)
        if summary_count:
            self.log(f"Added {summary_count:,} Claude summary notes.")
        return tracker.process(titles_file, vault, entries)

    def write_claude_summaries(self, data_dir, vault, entries):
        """Link Claude's exported summaries to the exact indexed transcripts."""
        # Pruned records and title indexes share creation-time and ID order within
        # a provider. A queue distinguishes even equal titles created in the same second.
        transcripts = {}
        for entry in entries:
            if entry["provider"] == "Claude":
                path = Path(entry["filename"]).as_posix().removeprefix("Claude/")
                key = (Path(path).parent.as_posix(), entry["title"], entry["iso_date"] + "T" + entry["time"])
                transcripts.setdefault(key, deque()).append(entry)
        if not transcripts:
            return 0

        source = Path(data_dir) / "Claude" / "pruned.json"
        if not source.is_file():
            source = Path(data_dir) / "pruned.json"
        if not source.is_file():
            return 0
        summary_root = Path(vault) / "Providers" / "Claude" / "summaries"
        added = 0
        with source.open(encoding="utf-8") as stream:
            for folder, conversation in iter_pruned_entries(stream):
                folder = folder.replace("\\", "/")
                provider = conversation.get("provider") or folder.partition("/")[0]
                if provider.casefold() != "claude":
                    continue
                timestamp = conversation.get("create_time") or conversation.get("update_time")
                key = (folder.removeprefix("Claude/"), conversation["title"], timestamp[:19].replace(" ", "T"))
                matches = transcripts.get(key)
                if not matches:
                    raise ValueError("A Claude record in pruned.json has no matching transcript in the title index.")
                entry = matches.popleft()
                summary = conversation.get("summary")
                if not isinstance(summary, str) or not summary.strip():
                    continue
                relative = Path(entry["filename"].removeprefix("Claude/")).with_suffix(".md")
                target = summary_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    note = target.open("x", encoding="utf-8", newline="\n")
                except FileExistsError:
                    continue
                try:
                    with note:
                        note.write(f"---\nprovider: Claude\nconversation_date: {entry['iso_date']}\n"
                                   f"tags: [chatinsights/summary]\n---\n\n# {entry['title']}\n\n"
                                   f"[[{entry['clean_filename']}|Open conversation]]\n\n{summary}")
                except OSError:
                    target.unlink()
                    raise
                added += 1
        return added

    def run_concept_tracker(self):
        output = self.result_directory()
        titles_file = output / "data" / "conversation_titles.txt"
        if not titles_file.is_file():
            messagebox.showerror("ChatInsights", "Process an export first to create the conversation title index.")
            return
        concepts = self.parse_concept_regex(self.concepts_text.get("1.0", tk.END))
        self.run_job(
            "Building concept notes…",
            lambda: self.analyze_vault(titles_file, output / "Obsidian" / "Concepts", concepts or None),
            self.tracker_finished,
        )

    def tracker_finished(self, stats):
        self.show_stats(stats)
        self.open_obsidian_btn.configure(state=tk.NORMAL)
        self.import_vault_btn.configure(state=tk.NORMAL)
        self.status_var.set("Vault built")

    def show_stats(self, stats):
        lines = [f"Processed {stats['conversations']:,} conversations",
                 f"Conversations without a concept match: {stats['orphaned']:,}", "", "Concept mentions:"]
        for concept, count in sorted(stats['concepts'].items(), key=lambda item: -item[1]):
            if count:
                lines.append(f"- {concept}: {count:,}")
        lines.extend(["", "Additional terms found:"])
        for term, count in sorted(stats['additional_terms'].items(), key=lambda item: -item[1])[:15]:
            lines.append(f"- {term}: {count:,}")
        self.stats_text.delete("1.0", tk.END)
        self.stats_text.insert(tk.END, "\n".join(lines))

    def copy_conversations_to_obsidian(self, data_dir, obsidian_dir, entries=None):
        """Add missing transcripts with Dataview dates, preserving edits to existing notes."""
        self.log("Copying conversation logs to Obsidian vault...")
        data_dir = Path(data_dir)
        if entries is None:
            entries = self.ConceptTracker.process_conversation_file(data_dir / "conversation_titles.txt")
        added = 0
        for entry in entries:
            relative = Path(entry["filename"])
            target = Path(obsidian_dir) / "Conversations" / relative.with_suffix(".md")
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with (data_dir / relative).open("rb") as source, target.open("xb") as note:
                header = f"---\nconversation_date: {entry['iso_date']}\n"
                if entry["provider"]:
                    header += f"provider: {entry['provider']}\n"
                try:
                    note.write((header + "---\n\n").encode("utf-8"))
                    shutil.copyfileobj(source, note)
                except OSError:
                    note.close()
                    target.unlink()
                    raise
            added += 1
        self.log(f"Added {added:,} Markdown transcripts to the vault.")
        return added

    def generate_training_data(self):
        output = self.result_directory()
        selection = self.training_provider_var.get()
        provider = None if selection == "All providers" else selection
        data = output / "data"
        if not (data / "pruned.json").is_file() and not (provider and (data / provider / "pruned.json").is_file()):
            messagebox.showerror("ChatInsights", "Process an export first to create the training source.")
            return
        kind = self.format_var.get()
        try:
            minimum = self.min_length_var.get()
        except tk.TclError:
            messagebox.showerror("ChatInsights", "Enter a whole number for the minimum instruction length.")
            return

        def finished(result):
            count, preview, target = result
            lines = [f"{selection} · {count:,} training pairs in {target}"]
            for pair in preview:
                lines.extend(["", f"Instruction: {pair['instruction'][:100]}", f"Response: {pair['response'][:100]}"])
            self.preview_text.delete("1.0", tk.END)
            self.preview_text.insert(tk.END, "\n".join(lines))
            self.status_var.set("Training data generated")

        self.run_job("Generating training data…",
                     lambda: self.export_training_data(output, kind, minimum, provider), finished)

    def export_training_data(self, output, kind, minimum, provider=None):
        import csv
        if provider is not None and provider not in PROVIDER_NAMES.values():
            raise ValueError("Choose an available provider.")
        if kind not in ("jsonl", "csv"):
            raise ValueError("Choose JSONL or CSV.")
        output = Path(output)
        data = output / "data"
        source_path = data / "pruned.json"
        scoped = provider is not None and (data / provider / "pruned.json").is_file()
        if scoped:
            source_path = data / provider / "pruned.json"
        basename = f"training_data_{provider}" if provider else "training_data"
        target = output / f"{basename}.{kind}"
        count = 0
        preview = []
        found = False
        with tempfile.TemporaryDirectory(dir=output, prefix=".chatinsights-") as staging:
            draft = Path(staging) / target.name
            with source_path.open(encoding="utf-8") as source, draft.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=("instruction", "response")) if kind == "csv" else None
                if writer:
                    writer.writeheader()
                for directory, conv in iter_pruned_entries(source):
                    directory_provider = directory.replace("\\", "/").split("/")[0]
                    if not conv.get("provider"):
                        if scoped:
                            conv["provider"] = provider
                        elif directory_provider in PROVIDER_NAMES.values():
                            conv["provider"] = directory_provider
                    if provider:
                        # Older mixed aggregates also identify the provider in the directory.
                        name = conv.get("provider") or ""
                        if name.casefold() != provider.casefold():
                            if scoped:
                                raise ValueError(f"Found another provider in the {provider} dataset.")
                            continue
                    found = True
                    for pair in self.iter_training_pairs(conv, minimum):
                        if writer:
                            writer.writerow(pair)
                        else:
                            out.write(json.dumps(pair, ensure_ascii=False) + "\n")
                        if len(preview) < 5:
                            preview.append(pair)
                        count += 1
            if provider and not found:
                raise ValueError(f"No conversations labelled {provider} were found. "
                                 "Choose All providers to include records from older exports without provider labels.")
            draft.replace(target)
        return count, preview, target

    def open_output(self):
        """Open the output directory"""
        output_dir = self.result_directory()
        if os.path.exists(output_dir):
            self.open_folder(output_dir)
        else:
            messagebox.showerror("Error", "Output directory does not exist")
    
    def open_obsidian(self):
        """Open the Obsidian vault directory"""
        obsidian_dir = self.result_directory() / "Obsidian" / "Concepts"
        if os.path.exists(obsidian_dir):
            self.open_folder(obsidian_dir)
        else:
            messagebox.showerror("Error", "Obsidian directory does not exist")
    
    def open_folder(self, path):
        """Open a folder in the default file explorer"""
        if sys.platform == 'win32':
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
    
    def apply_theme(self):
        """Apply the selected theme"""
        self.config["current_theme"] = self.theme_var.get()
        self.save_config()
        messagebox.showinfo("Theme Changed", "Theme will be fully applied when you restart the application")
    
    def save_settings(self):
        """Save current settings to config file"""
        self.config["output_dir"] = self.output_dir_var.get()
        self.config["user_name"] = self.user_name_var.get()
        self.config["assistant_name"] = self.assistant_name_var.get()
        self.config["system_name"] = self.system_name_var.get()
        self.config["current_theme"] = self.theme_var.get()
        
        if self.save_config():
            messagebox.showinfo("Settings Saved", "Your settings have been saved successfully")
    
    def reset_settings(self):
        """Reset settings to defaults"""
        if messagebox.askyesno("Reset Settings", "Are you sure you want to reset all settings to defaults?"):
            self.config = {
                "assistant_name": "Assistant",
                "user_name": "User",
                "system_name": "System",
                "output_dir": OUTPUT_DIR,
                "last_import_file": "",
                "themes": {
                    "dark": {"bg": "#2e2e2e", "fg": "#ffffff", "button": "#3d3d3d", "highlight": "#4a86e8"},
                    "light": {"bg": "#f0f0f0", "fg": "#333333", "button": "#e0e0e0", "highlight": "#4a86e8"}
                },
                "current_theme": "light",
                "last_platform": "auto"
            }
            
            self.output_dir_var.set(self.config["output_dir"])
            self.user_name_var.set(self.config["user_name"])
            self.assistant_name_var.set(self.config["assistant_name"])
            self.system_name_var.set(self.config["system_name"])
            self.theme_var.set(self.config["current_theme"])
            
            self.save_config()
            messagebox.showinfo("Settings Reset", "Settings have been reset to defaults")
    
    # ChatGPT processing functions
    @staticmethod
    def chatgpt_block_kind(message):
        """Classify by native source fields; public replies can themselves contain code or JSON."""
        author = message.get("author")
        role = author.get("role", "") if isinstance(author, dict) else ""
        metadata = message.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        content = message.get("content")
        content_type = content.get("content_type") if isinstance(content, dict) else None
        if role in NON_DIALOGUE_ROLES:
            return NON_DIALOGUE_ROLES[role]
        if role == "assistant":
            recipient = message.get("recipient") or metadata.get("recipient")
            if recipient and recipient != "all":
                return "tool_use"
            if message.get("channel") == "analysis" or content_type in ("thoughts", "reasoning_recap"):
                return "thinking"
            if content_type == "code":
                return "tool_use"
        if metadata.get("is_visually_hidden_from_conversation"):
            return "context"
        return "text" if role in ("user", "assistant") else "context"

    def chatgpt_message_kinds(self, conversation):
        kinds = {}
        for node_id, node in (conversation.get("mapping") or {}).items():
            msg = node.get("message") if isinstance(node, dict) else None
            if not isinstance(msg, dict):
                continue
            author = msg.get("author")
            if not isinstance(author, dict) or author.get("role") not in ("assistant", "user"):
                continue
            kind = self.chatgpt_block_kind(msg)
            if kind != "text":
                kinds[str(msg.get("id") or node_id)] = kind
        return kinds

    @staticmethod
    def reconcile_chatgpt_kinds(conversation, kinds):
        prompts = conversation.pop("_source_prompts", ())
        if not kinds:
            return
        # The winning snapshot may have treated a hidden user/context message
        # as a new prompt. Reattach its following blocks to the real prompt,
        # respecting genuine upload-only prompts that had no transcript text.
        replacements = {}
        prior = None
        for prompt in prompts:
            if prompt in kinds:
                replacements[prompt] = prior
            else:
                prior = prompt
        for message in conversation["messages"]:
            if message["message_id"] in kinds:
                message["kind"] = kinds[message["message_id"]]
            if message["prompt_id"] in replacements:
                message["prompt_id"] = replacements[message["prompt_id"]]

    def get_chatgpt_messages(self, conversation, prompt_order=None):
        """Read the selected branch in order, retaining role and prompt boundaries."""
        mapping = conversation.get("mapping") or {}
        current_node = conversation.get("current_node")
        branch, visited = [], set()
        while current_node in mapping and current_node not in visited:
            visited.add(current_node)
            node = mapping[current_node]
            if not isinstance(node, dict):
                break
            message = node.get("message")
            if isinstance(message, dict):
                branch.append((str(message.get("id") or current_node), message))
            current_node = node.get("parent")

        messages = []
        prompt_id = None
        for message_id, message in reversed(branch):
            content = message.get("content") or {}
            if not isinstance(content, dict):
                continue
            source_author = message.get("author")
            author = source_author.get("role", "") if isinstance(source_author, dict) else ""
            metadata = message.get("metadata")
            if author == "system" and not (isinstance(metadata, dict) and metadata.get("is_user_system_message")):
                continue
            content_type = content.get("content_type")
            has_text_parts = content_type in ("text", "multimodal_text")
            if not has_text_parts and not (author == "user" and content_type in ("file", "attachment", "file_attachment")):
                continue
            kind = self.chatgpt_block_kind(message)
            if author == "user" and kind == "text":
                # An image-only upload also starts a new prompt, even if no text is exportable.
                prompt_id = message_id
                if prompt_order is not None:
                    prompt_order.append(prompt_id)
            if not has_text_parts:
                continue
            parts = []
            for part in content.get("parts") or []:
                if isinstance(part, dict) and part.get("content_type") == "audio_transcription":
                    part = part.get("text")
                if isinstance(part, str) and part.strip():
                    parts.append(part)
            text = "\n".join(parts)
            if text:
                name = self.config.get(author + "_name", author)
                messages.append({"author": name, "text": text, "role": author, "kind": kind,
                                 "message_id": message_id, "prompt_id": prompt_id})

        return messages
    
    def get_chatgpt_model_slug(self, conversation):
        """Extract model_slug from ChatGPT conversation metadata"""
        mapping = conversation.get("mapping", {})
        
        # Look through all messages to find the model_slug
        for node_id, node in mapping.items():
            if not isinstance(node, dict):
                continue
            message = node.get("message")
            if not message or not isinstance(message, dict):
                continue
            
            metadata = message.get("metadata", {})
            if metadata and isinstance(metadata, dict):
                model_slug = metadata.get("model_slug")
                if model_slug:
                    return model_slug
        
        return conversation.get("default_model_slug") or "ChatGPT"
    
    def write_conversation(self, data_dir, provider, conv, month_sequence, multi_provider, sequence_width=4):
        """Write one transcript and return its path relative to data/ using vault separators."""
        provider_name = PROVIDER_NAMES[provider]
        timestamp = datetime.fromisoformat(conv["create_time"] or conv["update_time"])
        calendar_dir = timestamp.strftime("%Y/%m-%B")
        month_dir = f"{provider_name}/{calendar_dir}" if multi_provider else calendar_dir
        stamp = timestamp.strftime("%Y-%m-%d_%H-%M-%S")
        prefix = f"{stamp}_{timestamp.month:02d}.{month_sequence:0{sequence_width}d}"

        title = conv["title"]
        # Keep Unicode letters while reserving room for the prefix on byte-limited filesystems.
        safe_title = re.sub(r"[^\w]+", "_", title).strip("_")[:120]
        safe_title = safe_title.encode("utf-8")[:210].decode("utf-8", errors="ignore").rstrip("_")
        if sys.platform == "win32":
            # Without long-path support, Windows rejects paths of 260 characters or more.
            # Fit the title to the deepest note later created from this filename.
            stage = os.path.dirname(os.path.abspath(data_dir))
            folders = [("data", month_dir), ("Obsidian", "Concepts", "Conversations", month_dir)]
            if provider == "claude":
                folders.append(("Obsidian", "Concepts", "Providers", "Claude", "summaries", calendar_dir))
            deepest = max(_utf16_length(os.path.join(stage, *folder)) for folder in folders)
            room = WINDOWS_MAX_PATH - deepest - len(os.sep) - _utf16_length(f"{prefix}_.txt")
            if room < len("Untitled"):
                raise ValueError(f"The output directory path is too long for Windows: {stage}\n"
                                 "Choose an output folder with a shorter path.")
            safe_title = _truncate_utf16(safe_title, room).rstrip("_")
        os.makedirs(os.path.join(data_dir, month_dir), exist_ok=True)
        name = f"{prefix}_{safe_title or 'Untitled'}.txt"
        relative_path = f"{month_dir}/{name}"
        with open(os.path.join(data_dir, relative_path), "w", encoding="utf-8") as transcript:
            transcript.write(f"# Model: {conv['model']}\n# Title: {title}\n")
            transcript.write(f"# Date: {timestamp:%Y-%m-%d %H:%M:%S} UTC\n")
            if conv.get("summary"):
                transcript.write(f"\n## Conversation Summary\n{conv['summary']}\n")
            transcript.write(f"\n{'=' * 60}\n\n")
            for message in conv["messages"]:
                transcript.write(f"{message['author']}\n{message['text']}\n\n")
        return relative_path

    def get_claude_messages(self, conversation, turns=None):
        """Extract transcript blocks and retain the source reply tree for pair generation."""
        history = next(
            (conversation[key] for key in ("chat_messages", "messages", "message_history", "history", "chat")
             if isinstance(conversation.get(key), (list, dict))),
            [],
        )
        if isinstance(history, dict):
            history = [history[key] for key in sorted(history)]

        messages = []
        previous_id = None
        for index, message in enumerate(history):
            if isinstance(message, str):
                message = {"sender": "unknown", "text": message}
            if not isinstance(message, dict):
                continue
            sender = message.get("sender") or message.get("role") or message.get("author")
            if isinstance(sender, dict):
                sender = sender.get("role") or sender.get("name")
            sender = sender if isinstance(sender, str) and sender else "unknown"
            if sender.lower() in ("human", "user"):
                role = "user"
                author = self.config["user_name"]
            elif sender.lower() in ("assistant", "claude"):
                role = "assistant"
                author = self.config["assistant_name"]
            else:
                role = NON_DIALOGUE_ROLES.get(sender.lower(), "context")
                author = sender

            start = len(messages)
            content = message.get("content")
            if isinstance(content, list) and content:
                # Claude can wrap tool results in a user-role envelope.
                # A real upload (even without text) starts a new user turn.
                if (role == "user" and not message.get("attachments") and not message.get("files")
                        and all(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)):
                    role = "tool"
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    kind = block.get("type", "text")
                    block_author = author
                    if kind == "thinking":
                        text = block.get("thinking")
                        block_author += " (Thinking)"
                    elif kind == "text":
                        text = block.get("text")
                    elif kind == "tool_use":
                        text = f"[Using tool: {block.get('name') or 'unknown_tool'}]"
                        block_author += " (Tool Use)"
                    else:
                        continue
                    if isinstance(text, str) and text.strip():
                        part = {"author": block_author, "text": text}
                        if kind != "text":
                            part["kind"] = kind
                        elif role not in ("user", "assistant"):
                            part["kind"] = role
                        messages.append(part)
            else:
                text = message.get("text") or message.get("message") or content
                if isinstance(text, str) and text.strip():
                    part = {"author": author, "text": text}
                    if role not in ("user", "assistant"):
                        part["kind"] = role
                    messages.append(part)
            for attachment in message.get("attachments") or []:
                if not isinstance(attachment, dict):
                    continue
                extracted = attachment.get("extracted_content")
                if isinstance(extracted, str) and extracted.strip():
                    filename = attachment.get("file_name")
                    label = f"[Attachment: {filename}]" if filename else "[Attachment]"
                    messages.append({
                        "author": f"{author} (Attachment)",
                        "text": f"{label}\n{extracted}",
                        "kind": "attachment",
                    })
            if turns is not None:
                turn_id = str(message.get("uuid") or message.get("id") or f"turn-{index}")
                parent = message.get("parent_message_uuid", message.get("parent_id", previous_id))
                # A turn with no visible blocks can still connect a tool call to its answer.
                turns.append({"id": turn_id, "parent_id": None if parent is None else str(parent),
                              "role": role, "message_start": start, "message_end": len(messages)})
                previous_id = turn_id
        return messages
    
    def get_deepseek_messages(self, conversation, turns=None):
        """Read fragments in transcript order and retain the source reply tree."""
        messages = conversation.get("messages")
        if isinstance(messages, list):
            native = [(str(m.get("id", f"turn-{i}")), m, "parent_id" in m, m.get("parent_id"))
                      for i, m in enumerate(messages) if isinstance(m, dict)]
        else:
            native = [(str(node_id), node["message"], "parent" in node, node.get("parent"))
                      for node_id, node in (conversation.get("mapping") or {}).items()
                      if isinstance(node, dict) and isinstance(node.get("message"), dict)]
        # Keep the export's order. Per-session exports stamp a prompt and its reply
        # within milliseconds, often with the reply slightly earlier, so sorting by
        # inserted_at would place each reply before the prompt it answers.
        result = []
        previous_id = None
        for turn_id, message, has_parent, parent in native:
            fragments = [f for f in message.get("fragments") or [] if isinstance(f, dict)]
            role = (message.get("role") or "").lower()
            if not role:
                types = {f.get("type") for f in fragments}
                if "REQUEST" in types:
                    role = "user"
                elif types.intersection(("RESPONSE", "TEMPLATE_RESPONSE", "THINK")):
                    role = "assistant"
                elif message.get("files") or types.intersection(("FILE", "ATTACHMENT")):
                    role = "user"
                elif fragments:
                    role = "assistant"
                else:
                    role = "unknown"
            start = len(result)
            for fragment in fragments:
                content = fragment.get("content")
                if not isinstance(content, str) or not content.strip():
                    continue
                fragment_type = fragment.get("type") or ""
                author = self.config.get(role + "_name", role)
                if fragment_type in ("REQUEST", "RESPONSE", "TEMPLATE_RESPONSE"):
                    kind = "text"
                elif fragment_type == "THINK":
                    kind = "thinking"
                    author += " (Thinking)"
                elif fragment_type in ("FILE", "ATTACHMENT"):
                    kind = "attachment"
                elif fragment_type in ("TOOL_USE", "FUNCTION_CALL"):
                    kind = "tool_use"
                elif fragment_type.startswith("TOOL") or fragment_type in ("SEARCH", "READ_LINK", "PARTIAL_FILE_READ"):
                    kind = "tool"
                else:
                    kind = "context"
                if role not in ("user", "assistant"):
                    kind = NON_DIALOGUE_ROLES.get(role, "context")
                result.append({"author": author, "text": content, "role": role, "kind": kind})
            if turns is not None:
                if not has_parent:
                    parent = previous_id
                turns.append({"id": turn_id, "parent_id": None if parent is None else str(parent),
                              "role": role, "message_start": start, "message_end": len(result)})
                previous_id = turn_id
        return result

    def get_deepseek_model(self, conversation):
        """Use the model identifier when the DeepSeek export supplies one."""
        model = conversation.get("model")
        if model:
            return model
        for message in conversation.get("messages") or []:
            if isinstance(message, dict) and message.get("model"):
                return message["model"]
        for node in (conversation.get("mapping") or {}).values():
            message = node.get("message") if isinstance(node, dict) else None
            if isinstance(message, dict) and message.get("model"):
                return message["model"]
        return "DeepSeek"
    
    def claude_training_turns(self, conversation):
        messages = conversation["messages"]
        if "turns" in conversation:
            for turn in conversation["turns"]:
                blocks = messages[turn["message_start"]:turn["message_end"]]
                text = "\n\n".join(b["text"] for b in blocks if b.get("kind", "text") == "text")
                yield ClaudeTrainingTurn(turn["id"], turn["parent_id"], turn["role"], text)
            return

        # Older pruned files retain author labels and blocks, but no turn IDs.
        # Reconstruct speaking turns in transcript order for these files.
        authors = {}
        for role in ("user", "assistant"):
            name = self.config[f"{role}_name"]
            for suffix in ("", " (Thinking)", " (Tool Use)", " (Attachment)"):
                authors[name + suffix] = role
        # Standalone legacy tool rows have no public speaking turn of their own.
        messages = (b for b in messages if authors.get(b["author"]))
        previous_id = None
        for index, (role, blocks) in enumerate(groupby(messages, key=lambda b: authors[b["author"]])):
            turn_id = str(index)
            text = ""
            if role:
                text = "\n\n".join(b["text"] for b in blocks if b["author"] == self.config[f"{role}_name"]
                                   and b.get("kind", "text") == "text")
            yield ClaudeTrainingTurn(turn_id, previous_id, role or "unknown", text)
            previous_id = turn_id

    def iter_claude_training_pairs(self, conversation, min_length):
        """Walk native reply trees (Claude and DeepSeek both supply parent IDs)."""
        turns = {turn.id: turn for turn in self.claude_training_turns(conversation)}
        children = {}
        for turn in turns.values():
            children.setdefault(turn.parent_id, []).append(turn)
        for prompt in turns.values():
            if prompt.role != "user" or not prompt.text or len(prompt.text) < min_length:
                continue
            # All non-user nodes can connect a prompt to its public reply.
            # Follow each branch until its next real user turn or its end.
            pending = [(t, (), None, frozenset({prompt.id}))
                       for t in reversed(children.get(prompt.id, ())) if t.role != "user"]
            emitted = set()
            while pending:
                turn, chunks, last_text_id, visited = pending.pop()
                if turn.id in visited:
                    continue
                visited = visited | {turn.id}
                if turn.role == "assistant" and turn.text:
                    chunks = (*chunks, turn.text)
                    last_text_id = turn.id
                following = children.get(turn.id, ())
                continuations = [t for t in following if t.role != "user" and t.id not in visited]
                if (not continuations or any(t.role == "user" for t in following)) and chunks:
                    if last_text_id not in emitted:
                        yield {"instruction": prompt.text, "response": "\n\n".join(chunks)}
                        emitted.add(last_text_id)
                pending.extend((child, chunks, last_text_id, visited) for child in reversed(continuations))

    def iter_training_pairs(self, conversation, min_length):
        provider = conversation.get("provider") or ""
        if ("turns" in conversation or provider.casefold() == "claude"
                or (not provider and str(conversation.get("model")).casefold().startswith("claude"))):
            yield from self.iter_claude_training_pairs(conversation, min_length)
            return
        # Selected ChatGPT branches and older flattened DeepSeek transcripts.
        # A new prompt ends the previous answer; tool results between answer
        # fragments do not. Native prompt IDs preserve even a textless upload.
        prompt = None
        answer = []
        aliases = {self.config["user_name"]: "user", self.config["assistant_name"]: "assistant"}
        for message in conversation["messages"]:
            if message.get("kind", "text") != "text":
                continue
            role = message.get("role") or aliases.get(message["author"])
            if role == "user":
                if prompt is not None and answer:
                    yield {"instruction": prompt["text"], "response": "\n\n".join(answer)}
                prompt = message if message["text"].strip() and len(message["text"]) >= min_length else None
                answer = []
            elif role == "assistant" and prompt is not None and message["text"].strip():
                if "prompt_id" not in message or message["prompt_id"] == prompt.get("message_id"):
                    answer.append(message["text"])
        if prompt is not None and answer:
            yield {"instruction": prompt["text"], "response": "\n\n".join(answer)}

    def create_training_pairs(self, pruned_data, output_file=None, min_length=10):
        """Convert conversation data to instruction-response pairs for fine-tuning."""
        if output_file is None:
            output_file = os.path.join(self.config["output_dir"], "data", "training_data.jsonl")
        
        training_pairs = [pair for group in pruned_data.values() for conv in group
                          for pair in self.iter_training_pairs(conv, min_length)]

        # Write to the appropriate format
        if output_file.endswith('.jsonl'):
            # Write to JSONL format (one JSON object per line)
            with open(output_file, 'w', encoding='utf-8') as f:
                for pair in training_pairs:
                    f.write(json.dumps(pair, ensure_ascii=False) + '\n')
        
        elif output_file.endswith('.csv'):
            # Write to CSV format
            import csv
            with open(output_file, 'w', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(["instruction", "response"])
                for pair in training_pairs:
                    writer.writerow([pair["instruction"], pair["response"]])
        
        self.log(f"Created {len(training_pairs)} training pairs in {output_file}")
        return training_pairs
    
    def generate_conversation_titles(self, data_dir, entries, provider=None):
        """Index transcripts from this run in chronological order with their full original titles."""
        titles_file = os.path.join(data_dir, "conversation_titles.txt")
        with open(titles_file, "w", encoding="utf-8") as index:
            _write_title_header(index, provider)
            for number, (relative_path, title) in enumerate(entries, 1):
                # JSON quoting keeps titles containing newlines or tabs on one index line.
                index.write(f"{number}. {relative_path}\t{json.dumps(title, ensure_ascii=False)}\n")
        return titles_file

    def cleanup_empty_untitled_files(self, data_dir):
        """
        Find and handle files that are named 'untitled' and have 0KB size
        This method should be called after Claude conversation processing
        """
        empty_untitled_files = []
        cleanup_dir = os.path.join(data_dir, "_empty_untitled_cleanup")
        
        # Scan through all subdirectories in data_dir
        for root, dirs, files in os.walk(data_dir):
            # Skip the cleanup directory itself
            if "_empty_untitled_cleanup" in root:
                continue
                
            for file in files:
                if file.endswith('.txt'):
                    file_path = os.path.join(root, file)
                    
                    # Check if file contains "untitled" (case insensitive) and is 0KB
                    if 'untitled' in file.lower():
                        file_size = os.path.getsize(file_path)
                        if file_size == 0:
                            empty_untitled_files.append(file_path)
        
        if empty_untitled_files:
            self.log(f"\nFound {len(empty_untitled_files)} empty untitled files:")
            
            # Create cleanup directory
            os.makedirs(cleanup_dir, exist_ok=True)
            
            # Create a log file for the cleanup
            cleanup_log_path = os.path.join(cleanup_dir, f"cleanup_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
            
            with open(cleanup_log_path, 'w', encoding='utf-8') as log_file:
                log_file.write(f"Empty Untitled Files Cleanup Log\n")
                log_file.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                log_file.write(f"Found {len(empty_untitled_files)} empty untitled files\n\n")
                
                for file_path in empty_untitled_files:
                    # Log the file
                    self.log(f"  - {file_path}")
                    log_file.write(f"{file_path}\n")
                    
                    # Move the file to cleanup directory
                    relative_path = os.path.relpath(file_path, data_dir)
                    new_path = os.path.join(cleanup_dir, relative_path)
                    
                    # Create subdirectories if needed
                    os.makedirs(os.path.dirname(new_path), exist_ok=True)
                    
                    # Move the file
                    shutil.move(file_path, new_path)
            
            self.log(f"\nMoved empty untitled files to: {cleanup_dir}")
            self.log(f"Cleanup log saved to: {cleanup_log_path}")
            
            # Return statistics
            return {
                'count': len(empty_untitled_files),
                'cleanup_dir': cleanup_dir,
                'log_file': cleanup_log_path
            }
        else:
            self.log("\nNo empty untitled files found.")
            return {
                'count': 0,
                'cleanup_dir': None,
                'log_file': None
            }
    
    # Concept tracker implementation
    class ConceptTracker:
        """
        Analyzes conversation titles and dialogue excerpts to track concepts and terminology over time
        and generate Obsidian markdown files for concept tracking.
        """
        
        def __init__(self, core_concepts=None):
            self.core_concepts = compile_concepts(DEFAULT_CONCEPTS) if core_concepts is None else core_concepts
            self.note_names = self._concept_note_names()

        def _concept_note_names(self):
            names = {}
            used = {"concepts-moc", "concept-dashboard", "recurring-terms"}
            for concept in self.core_concepts:
                stem = re.sub(r"[^\w-]+", "_", concept).strip("_") or "Concept"
                stem = stem.encode("utf-8")[:180].decode("utf-8", errors="ignore")
                if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", stem, re.I):
                    stem += "_concept"
                name = stem
                suffix = 1
                while name.casefold() in used:
                    suffix += 1
                    name = f"{stem}_{suffix}"
                used.add(name.casefold())
                names[concept] = name
            return names

        @staticmethod
        def wiki_link(target, label):
            label = re.sub(r"[\[\]|\r\n]+", " ", label).strip()
            return f"[[{target}|{label}]]" if label and label != target else f"[[{target}]]"

        @staticmethod
        def process_conversation_file(filename):
            """Read current date-first transcript paths and older title-first index entries."""
            filename = Path(filename)
            single_provider = None
            providers = {name.casefold(): name for name in PROVIDER_NAMES.values()}
            current = re.compile(
                r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})_"
                r"(?P<hour>\d{2})-(?P<minute>\d{2})-(?P<second>\d{2})_"
                r"\d{2}\.\d+_(?P<title>.+)\.txt"
            )
            legacy = re.compile(
                r"(?P<title>.+)_(?P<day>\d{2})_(?P<month>\d{2})_(?P<year>\d{4})_"
                r"(?P<hour>\d{2})_(?P<minute>\d{2})_(?P<second>\d{2})\.txt"
            )
            conversations = []
            with open(filename, encoding="utf-8") as index:
                for line in index:
                    if line.startswith("provider: "):
                        single_provider = providers.get(line.partition(":")[2].strip().casefold())
                        continue
                    entry = re.fullmatch(r"(\d+)\. (.+)", line.rstrip("\r\n"))
                    if not entry:
                        continue
                    relative_path, _, encoded_title = entry[2].partition("\t")
                    relative_path = relative_path.replace("\\", "/")
                    parts = relative_path.split("/")
                    if any(part in ("", ".", "..") or ":" in part for part in parts):
                        continue
                    match = current.fullmatch(parts[-1]) or legacy.fullmatch(parts[-1])
                    if not match:
                        continue
                    fields = match.groupdict()
                    title = json.loads(encoded_title) if encoded_title else fields["title"].replace("_", " ")
                    conversations.append({
                        **fields, "id": int(entry[1]), "title": title, "filename": relative_path,
                        "clean_filename": "Conversations/" + relative_path[:-4],
                        "provider": providers.get(parts[0].casefold()),
                        "iso_date": f"{fields['year']}-{fields['month']}-{fields['day']}",
                        "date": f"{fields['day']}/{fields['month']}/{fields['year']}",
                        "time": f"{fields['hour']}:{fields['minute']}:{fields['second']}",
                    })
            # Early v4 single-provider indexes stored the provider only in pruned.json.
            if conversations and not any(c["provider"] for c in conversations):
                pruned = filename.parent / "pruned.json"
                if single_provider is None and pruned.is_file():
                    with pruned.open(encoding="utf-8") as source:
                        first = next(iter_pruned_conversations(source), {})
                    single_provider = providers.get(str(first.get("provider", "")).casefold())
                for conv in conversations:
                    conv["provider"] = single_provider

            # v3 indexes stored bare filenames; resolve their month folders to make full vault links.
            legacy_names = {c["filename"] for c in conversations if "/" not in c["filename"]}
            if legacy_names:
                actual = {}
                for root, dirs, files in os.walk(filename.parent):
                    dirs[:] = [d for d in dirs if d != "_empty_untitled_cleanup"]
                    for name in legacy_names.intersection(files):
                        actual[name] = (Path(root) / name).relative_to(filename.parent).as_posix()
                for conv in conversations:
                    if conv["filename"] in actual:
                        conv["filename"] = actual[conv["filename"]]
                        conv["clean_filename"] = "Conversations/" + conv["filename"][:-4]
            return conversations

        def match_excerpts(self, conversations, excerpts_file):
            """Record the concepts that recur across each conversation's dialogue windows.

            Returns False for builds made before excerpts were saved; those match titles only.
            """
            excerpts_file = Path(excerpts_file)
            if not excerpts_file.is_file():
                return False
            by_path = {conv["filename"]: conv for conv in conversations}
            with excerpts_file.open(encoding="utf-8") as stream:
                for line in stream:
                    record = json.loads(line)
                    conv = by_path.get(record["path"])
                    if conv is None:
                        continue
                    windows = record.get("windows") or [record.get("text", "")]
                    need = 1 if len(windows) <= 2 else WINDOW_MIN_HITS
                    found = set()
                    body_patterns = getattr(self.core_concepts, "body_patterns", self.core_concepts)
                    for name, pattern in body_patterns.items():
                        if pattern is None:
                            continue
                        hits = 0
                        for index, window in enumerate(windows):
                            if pattern.search(window):
                                hits += 1
                                if hits >= need:
                                    found.add(name)
                                    break
                            elif hits + len(windows) - index - 1 < need:
                                break
                    conv["content_concepts"] = frozenset(found)
            return True

        def extract_concepts(self, conversations):
            """Match concepts in each title and across its saved dialogue windows."""
            concept_mentions = {concept: [] for concept in self.core_concepts}
            for conv in conversations:
                found = conv.get("content_concepts", ())
                for concept, pattern in self.core_concepts.items():
                    if concept in found or pattern.search(conv['title']):
                        concept_mentions[concept].append(conv)
            return concept_mentions
        
        @staticmethod
        def distinct_titles(conversations):
            return {title for conv in conversations if (title := " ".join(conv["title"].casefold().split()))}

        def extract_additional_terms(self, conversations, min_occurrences=3):
            """Count a word once per distinct title, ignoring case and tracker vocabulary."""
            counts = Counter()
            for title in self.distinct_titles(conversations):
                words = set(re.findall(r"\b[^\W\d_]+(?:['-][^\W\d_]+)*\b", title))
                counts.update(word for word in words if len(word) >= 3 and word not in TITLE_STOPWORDS)
            return {
                word: count for word, count in counts.items()
                if count >= min_occurrences and not any(p.fullmatch(word) for p in self.core_concepts.values())
            }

        def suggested_categories(self, conversations):
            """Promote an optional subject only when multiple related cues recur independently."""
            titles = self.distinct_titles(conversations)
            existing = {re.sub(r"\W|_", "", name.casefold()) for name in self.core_concepts}
            suggestions = {}
            for category, cues in CATEGORY_CUES.items():
                if re.sub(r"\W|_", "", category.casefold()) in existing:
                    continue
                branches = "|".join(f"(?P<cue{i}>{cue})" for i, cue in enumerate(cues))
                matcher = re.compile(r"\b(?:" + branches + r")\b", re.I)
                # The index groups inflections together and keeps overlapping titles from
                # inflating coverage. Only observed, still-untracked terms enter the rule.
                hits = {}
                for title in titles:
                    for match in matcher.finditer(title):
                        hits.setdefault(match.lastgroup, {}).setdefault(match.group(), set()).add(title)
                terms = {}
                supported_cues = 0
                for forms in hits.values():
                    novel = {form: seen for form, seen in forms.items()
                             if not any(p.fullmatch(form) for p in self.core_concepts.values())}
                    if novel and len(set.union(*novel.values())) >= 2:
                        supported_cues += 1
                        terms.update(novel)
                if supported_cues >= 2:
                    coverage = len(set.union(*terms.values()))
                    if coverage >= 3:
                        suggestions[category] = (sorted(terms), coverage)
            return suggestions

        def recurring_topics(self, conversations, vocabulary):
            """Discover common-noun collocations without assigning an unknown word to a domain."""
            # Many generated chat titles end in workflow labels such as "implementation
            # assistance". Even when frequent, these make poor standalone subject names.
            boilerplate = set("""
                analysis assistance comparison configuration creation debugging design development
                discussion editing enhancement evaluation example examples exploration generation guide
                implementation improvement insights integration management methodology overview planning
                processing project projects refinement report request research resolution results review
                solution solutions strategies strategy suggestions summary support synthesis testing tips
                troubleshooting update validation verification workflow
            """.split())
            head_nouns = set("""
                accessibility architecture chemistry conservation ecology education energy finance
                habitat health imaging infrastructure logistics materials mechanics medicine physics
                policy recovery restoration safety security storage supply therapy tourism transport
            """.split())
            word_pattern = re.compile(r"(?<![\w'-])[^\W\d_]{3,}(?![\w'-])")
            seen_titles, names = set(), set()
            word_counts, pairs = Counter(), {}
            for conv in conversations:
                title = " ".join(conv["title"].split())
                key = title.casefold()
                if key in seen_titles:
                    continue
                seen_titles.add(key)
                spans = list(word_pattern.finditer(title))
                words = [span.group().casefold() for span in spans]
                word_counts.update(set(words))
                for i, span in enumerate(spans):
                    token = span.group()
                    # Acronyms and mixed-case identifiers are usually names. In
                    # sentence-case prose a capitalised word mid-title can be one too.
                    if (token.isupper() or any(c.isupper() for c in token[1:]) or
                            (i and token.istitle() and spans[i - 1].group().islower())):
                        names.add(words[i])
                for i, (left, right) in enumerate(zip(spans, spans[1:])):
                    first, head = words[i:i + 2]
                    if not title[left.end():right.start()].isspace():
                        continue
                    if (first == head or first in TITLE_STOPWORDS or head in TITLE_STOPWORDS or
                            first in boilerplate or head in boilerplate):
                        continue
                    if head not in head_nouns and not head.endswith(
                            ("ation", "ition", "ology", "ography", "ometry", "omics", "istics", "therapy", "culture")):
                        continue
                    context = frozenset(words) - {first, head} - TITLE_STOPWORDS - boilerplate
                    if context:
                        phrase = first + " " + head
                        contexts, lowercase = pairs.setdefault(phrase, (set(), set()))
                        contexts.add(context)
                        if right.group().islower() and (left.group().islower() or left.start() == 0):
                            lowercase.add(context)

            existing_names = {re.sub(r"[\W_]+", "", name.casefold()) for name in self.core_concepts}
            candidates = []
            for phrase, (contexts, lowercase) in pairs.items():
                first, head = phrase.split(" ")
                if len(contexts) < 3 or not lowercase or first in names or head in names:
                    continue
                # Near-identical templates with a single extra word should count once.
                distinct = []
                for context in sorted(contexts, key=lambda c: (len(c), sorted(c))):
                    if all(len(context & other) / len(context | other) < 0.5 for other in distinct):
                        distinct.append(context)
                support = len(distinct)
                association = support / min(word_counts[first], word_counts[head])
                if support < 3 or association < 0.4:
                    continue
                if phrase.replace(" ", "") in existing_names or any(p.search(phrase) for p in self.core_concepts.values()):
                    continue
                if any(phrase == name.casefold() or phrase in forms for name, (forms, _) in vocabulary.items()):
                    continue
                candidates.append((phrase, support, association))
            ranked = sorted(candidates, key=lambda item: (-item[1], -item[2], item[0]))
            return [(phrase, support) for phrase, support, _ in ranked[:6]]


        def analyze_concept_evolution(self, concept_mentions, conversations):
            """Analyze how concepts evolved over time."""
            evolution = {}
            
            for concept, mentions in concept_mentions.items():
                if not mentions:
                    continue
                    
                # Sort mentions by date
                mentions.sort(key=lambda x: f"{x['year']}-{x['month']}-{x['day']}")
                
                # Group by year-month
                monthly_counts = {}
                for conv in mentions:
                    month_key = f"{conv['year']}-{conv['month']}"
                    if month_key not in monthly_counts:
                        monthly_counts[month_key] = 0
                    monthly_counts[month_key] += 1
                
                # Calculate first and last mention
                first_mention = mentions[0]
                last_mention = mentions[-1]
                
                evolution[concept] = {
                    'first_mention': first_mention,
                    'last_mention': last_mention,
                    'monthly_trend': monthly_counts,
                    'total_mentions': len(mentions)
                }
            
            return evolution
        
        def find_related_concepts(self, concept_mentions, threshold=0.3):
            """Find concepts that frequently appear together."""
            related = {}
            
            # For each concept pair, calculate co-occurrence
            concepts = list(concept_mentions.keys())
            for i, concept1 in enumerate(concepts):
                if not concept_mentions[concept1]:  # Skip empty concepts
                    continue
                    
                related[concept1] = []
                
                for j, concept2 in enumerate(concepts):
                    if i == j or not concept_mentions[concept2]:
                        continue
                    
                    # Get sets of conversation IDs for each concept
                    conv_ids1 = {conv['id'] for conv in concept_mentions[concept1]}
                    conv_ids2 = {conv['id'] for conv in concept_mentions[concept2]}
                    
                    # Calculate overlap ratio 
                    intersection = len(conv_ids1.intersection(conv_ids2))
                    if intersection > 0:
                        # Use Jaccard similarity coefficient
                        similarity = intersection / len(conv_ids1.union(conv_ids2))
                        
                        if similarity >= threshold:
                            related[concept1].append({
                                'concept': concept2,
                                'similarity': similarity,
                                'shared_conversations': intersection
                            })
            
            # Sort related concepts by similarity
            for concept in related:
                related[concept].sort(key=lambda x: x['similarity'], reverse=True)
            
            return related

        @staticmethod
        def note_path(stem, provider=None):
            return f"Providers/{provider}/{stem}" if provider else stem

        def write_navigation(self, note, provider, providers, current):
            """Link to generated pages without relying on duplicate note basenames."""
            if provider:
                note.write("[All providers](../../Concepts-MOC.md) · ")
            links = [self.wiki_link(self.note_path(stem, provider), label) for stem, label in (
                ("Concepts-MOC", "Concept index"),
                ("Concept-Dashboard", "Dashboard"),
                ("Recurring-Terms", "Recurring terms"),
            ) if stem != current]
            note.write(" · ".join(links) + "\n\n")
            if not provider and providers:
                links = [self.wiki_link(self.note_path("Concepts-MOC", name), name) for name in providers]
                note.write("Provider indexes: " + " · ".join(links) + "\n\n")

        def generate_concept_notes(self, concept_mentions, evolution, related_concepts, output_dir, provider=None):
            """Generate Obsidian notes for each concept."""
            os.makedirs(output_dir, exist_ok=True)
            
            for concept, mentions in concept_mentions.items():
                if not mentions:
                    continue
                    
                # Sort mentions by date
                mentions.sort(key=lambda x: f"{x['year']}-{x['month']}-{x['day']}")
                
                note_name = self.note_names[concept]
                filename = os.path.join(output_dir, f"{note_name}.md")
                
                with open(filename, 'w', encoding='utf-8') as f:
                    # YAML frontmatter
                    f.write(f"---\n")
                    f.write(f"concept: {json.dumps(concept, ensure_ascii=False)}\n")
                    f.write(f"first_mention: {evolution[concept]['first_mention']['iso_date']}\n")
                    f.write(f"last_mention: {evolution[concept]['last_mention']['iso_date']}\n")
                    f.write(f"mentions: {len(mentions)}\n")
                    f.write(f"concept_scope: {provider or 'All providers'}\n")
                    
                    # Add related concepts to frontmatter
                    if related_concepts.get(concept):
                        f.write("related:\n")
                        for related in related_concepts[concept][:5]:  # Top 5 related
                            f.write(f"  - {json.dumps(related['concept'], ensure_ascii=False)}\n")
                    
                    f.write("tags:\n")
                    f.write("  - chatinsights/concept\n")
                    f.write(f"  - concept/{note_name.lower()}\n")
                    f.write(f"  - tracking\n")
                    f.write(f"---\n\n")
                    
                    # Content
                    f.write(f"# {concept}\n\n")
                    f.write(self.wiki_link(self.note_path("Concepts-MOC", provider),
                                           f"{provider or 'All providers'} concept index") + "\n\n")
                    
                    f.write(f"## Overview\n")
                    f.write(f"Concept tracked across {len(mentions)} conversations from {evolution[concept]['first_mention']['date']} to {evolution[concept]['last_mention']['date']}.\n\n")
                    
                    # Evolution section
                    f.write("## Evolution\n")
                    f.write("Monthly mentions:\n\n")
                    
                    for month, count in evolution[concept]['monthly_trend'].items():
                        f.write(f"- {month}: {count} conversations\n")
                    
                    # Related concepts section
                    if related_concepts.get(concept):
                        f.write("\n## Related Concepts\n")
                        for related in related_concepts[concept][:5]:
                            name = related['concept']
                            link = self.wiki_link(self.note_path(self.note_names[name], provider), name)
                            f.write(f"- {link} - {related['shared_conversations']} shared conversations ({related['similarity']:.2f} similarity)\n")
                    
                    # Chronological mentions
                    f.write("\n## Chronological Mentions\n\n")
                    for conv in mentions:
                        link = self.wiki_link(conv['clean_filename'], conv['title'])
                        f.write(f"- {link} - {conv['date']}\n")

        def generate_moc(self, concept_mentions, evolution, output_dir, provider, providers, conversations):
            """Write the scoped concept index, including a plain Markdown list for every reader."""
            title = f"{provider} Concepts" if provider else "Concepts"
            with (output_dir / "Concepts-MOC.md").open("w", encoding="utf-8") as note:
                note.write(f"---\ntags: [MOC, concepts]\n---\n\n# {title} Map of Content\n\n")
                self.write_navigation(note, provider, providers, "Concepts-MOC")
                if conversations:
                    days = [c["iso_date"] for c in conversations]
                    note.write(f"{len(days):,} conversations from {min(days)} to {max(days)}.\n\n")
                note.write("## Key Concepts\n\n")
                for concept, mentions in sorted(concept_mentions.items(), key=lambda item: -len(item[1])):
                    if mentions:
                        target = self.note_path(self.note_names[concept], provider)
                        link = self.wiki_link(target, concept)
                        first = evolution[concept]["first_mention"]["iso_date"]
                        note.write(f"- {link} — {len(mentions):,} mentions since {first}\n")
                note.write("\n## Concept dates and counts\n\n")
                moc = self.note_path("Concepts-MOC", provider)
                note.write('```dataview\nTABLE WITHOUT ID link(file.path, concept) AS "Concept", '
                           'mentions AS "Mentions", first_mention AS "First mention", last_mention AS "Last mention"\n'
                           f'FROM outgoing([[{moc}]]) AND #chatinsights/concept\nSORT mentions DESC, concept ASC\n```\n')

        def generate_dashboard(self, output_dir, provider, providers, conversations):
            """Query the indexed conversations' dates and the concept notes linked by this MOC."""
            title = f"{provider} Concept Tracking" if provider else "Concept Tracking"
            moc = self.note_path("Concepts-MOC", provider)
            concept_source = f"FROM outgoing([[{moc}]]) AND #chatinsights/concept"
            folder = "Conversations"
            if provider and all(c["filename"].startswith(provider + "/") for c in conversations):
                folder += "/" + provider
            # Earlier v4 builds encode UTC creation day at the start of the filename.
            # Existing transcripts can contain arbitrary inline Date fields in their text.
            date_expr = "default(date(substring(file.name, 0, 10)), conversation_date)"
            with (output_dir / "Concept-Dashboard.md").open("w", encoding="utf-8") as note:
                note.write(f"---\ntags: [dashboard, concepts]\n---\n\n# {title} Dashboard\n\n")
                self.write_navigation(note, provider, providers, "Concept-Dashboard")
                note.write("## Conversation timeline\n\n")
                note.write(f'```dataview\nCALENDAR {date_expr}\nFROM "{folder}"\nWHERE typeof({date_expr}) = "date"\n```\n\n')
                monthly = Counter(c["iso_date"][:7] for c in conversations)
                note.write("> [!info]- Conversations by month\n> | Month | Conversations |\n> | --- | ---: |\n")
                for month, count in sorted(monthly.items()):
                    note.write(f"> | {month} | {count:,} |\n")
                note.write('\n## Top concepts\n\n```dataview\nTABLE WITHOUT ID link(file.path, concept) AS "Concept", '
                           f'mentions AS "Mentions"\n{concept_source}\nSORT mentions DESC, concept ASC\nLIMIT 10\n```\n\n')
                note.write('## Most recently mentioned\n\n```dataview\nTABLE WITHOUT ID link(file.path, concept) AS "Concept", '
                           f'last_mention AS "Last mention"\n{concept_source}\nSORT last_mention DESC, concept ASC\nLIMIT 5\n```\n')

        def generate_term_analysis(self, terms, output_dir, conversations):
            """Export the exact active tracker and a paste-ready, evidence-supported revision."""
            source = getattr(self.core_concepts, "source_lines", {})
            active = "\n".join(source.get(name, f"{name}: {pattern.pattern}")
                               for name, pattern in self.core_concepts.items())
            suggestions = self.suggested_categories(conversations)
            phrases = self.recurring_topics(conversations, suggestions)
            proposed = [active] if active else []
            for category, (forms, _) in suggestions.items():
                # Literal titles can include punctuation, for example a slash in TCP/IP.
                literals = [form if re.fullmatch(r"[\w'-]+(?: [\w'-]+)*", form)
                            else r"(?<!\w)" + re.escape(form) + r"(?!\w)" for form in forms]
                proposed.append(f"{category}: " + " | ".join(literals))
            proposed.extend(f"{phrase.title()}: {phrase}" for phrase, _ in phrases)
            proposed = "\n".join(proposed)
            fence = chr(96) * max([3] + [len(run) + 1 for run in re.findall(r"\x60+", proposed)])
            terms_path = os.path.join(output_dir, "Recurring-Terms.md")
            with open(terms_path, "w", encoding="utf-8") as note:
                note.write("---\ntags:\n  - terminology\n  - analysis\n---\n\n")
                note.write("# Recurring Terms in Conversations\n\n")
                note.write("## Tracker used for this build\n\n")
                note.write(f"{fence}text\n{active}\n{fence}\n\n")
                note.write("## Suggested tracker for the next build\n\n")
                if suggestions or phrases:
                    note.write("Copy this complete block into **Core Concepts to Track** to use the additions.\n\n")
                else:
                    note.write("The current tracker is ready to reuse. No additional category met the evidence threshold.\n\n")
                note.write(f"{fence}text\n{proposed}\n{fence}\n\n")
                note.write("## Evidence for new categories\n\n")
                note.write("Vocabulary-based categories need at least two related cues from their "
                           "subject dictionary. Each cue must appear in two distinct titles, with at least "
                           "three titles across the category. Inflections count as one cue. Only observed "
                           "terms outside the active rules enter the suggestion.\n\n")
                for category, (forms, count) in suggestions.items():
                    note.write(f"- **{category}** · {count} distinct titles · {', '.join(forms)}\n")
                note.write("\nThe tracker also looks for recurring two-word subjects in these titles. "
                           "A phrase needs at least three different surrounding contexts and must appear "
                           "in at least 40% of the titles containing its rarer word. "
                           "Up to six such phrases can become standalone categories.\n\n")
                for phrase, count in phrases:
                    note.write(f"- **{phrase.title()}** · {count} distinct title contexts\n")
                note.write("\n## Term frequency\n\n")
                note.write("These additional words occur in at least three distinct titles. "
                           "Capitalisation and repeated uses in a title count once.\n\n")
                for term, count in sorted(terms.items(), key=lambda item: (-item[1], item[0])):
                    note.write(f"- **{term}** · {count} titles\n")
                if not terms:
                    note.write("No additional terms reached three distinct titles.\n")

        def _write_scope(self, conversations, output_dir, provider, providers):
            concept_mentions = self.extract_concepts(conversations)
            evolution = self.analyze_concept_evolution(concept_mentions, conversations)
            related_concepts = self.find_related_concepts(concept_mentions)
            
            # Generate Obsidian files
            os.makedirs(output_dir, exist_ok=True)
            self.generate_concept_notes(concept_mentions, evolution, related_concepts, output_dir, provider)
            self.generate_moc(concept_mentions, evolution, output_dir, provider, providers, conversations)
            self.generate_dashboard(output_dir, provider, providers, conversations)
            
            # Additional analysis
            additional_terms = self.extract_additional_terms(conversations)
            self.generate_term_analysis(additional_terms, output_dir, conversations)
            
            # Calculate orphaned conversations (conversations with no concept matches)
            conversations_with_concepts = set()
            for mentions in concept_mentions.values():
                for conv in mentions:
                    conversations_with_concepts.add(conv['id'])
            
            orphaned_count = len(conversations) - len(conversations_with_concepts)
            
            return {
                'conversations': len(conversations),
                'orphaned': orphaned_count,
                'concepts': {concept: len(mentions) for concept, mentions in concept_mentions.items()},
                'additional_terms': additional_terms
            }

        def process(self, input_file, output_dir, conversations=None):
            """Build the combined index and one independently computed index per provider."""
            if conversations is None:
                conversations = self.process_conversation_file(input_file)
            output_dir = Path(output_dir)
            groups = {}
            for conversation in conversations:
                if conversation["provider"]:
                    groups.setdefault(conversation["provider"], []).append(conversation)
            providers = sorted(groups)
            result = self._write_scope(conversations, output_dir, None, providers)
            for provider in providers:
                self._write_scope(groups[provider], output_dir / "Providers" / provider, provider, providers)
            return result

def main():
    root = tk.Tk()
    app = ChatInsightsApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
