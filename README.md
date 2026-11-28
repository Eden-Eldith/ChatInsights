# ChatInsights v4

> [!IMPORTANT]
> **If you're downloading ChatInsights again, build v4 into a new, empty folder.** The main download, `chat-insights-app.py`, now creates a different vault layout. It groups chats by year and month, adds provider folders for mixed imports, and puts the date first in filenames.
>
> To keep an earlier vault's structure, **do not select that vault, a folder inside it, or its previous ChatInsights output directory as the v4 output**. You can use the same source JSONs. To continue building with the previous layout, use [ChatInsights v3.1](Versions/chat-insights-app-V-3.1.py).

## The Personal Knowledge Graph You Didn't Know You Already Wrote
![My Personal Vault](https://i.imgur.com/6J00Gu1.png)
ChatInsights builds one Obsidian vault from your **ChatGPT, Claude and DeepSeek** JSON exports. Select files or folders from any combination of providers, choose an output directory and build. Concept notes link to matching conversation titles across the vault. The app also extracts training pairs for LLM fine-tuning.
> ⚡️ Inspired by this Reddit post: [Mining Your AI Conversation History — r/ChatGPTPro](https://www.reddit.com/r/ChatGPTPro/comments/1jzzgie/mining_your_ai_conversation_history_the_complete/)
>
> While I originally built this tool to manage my own GPT conversations, this post aligned so perfectly with the vision that I decided to finalize and share it.

---

## 🆕 What's New

### Version 4 · November 2026

| Version | Platforms Supported | Key Features |
|---------|---------------------|--------------|
| v1 | ChatGPT only | Basic conversation export, concept tracking, training data |
| v2 | ChatGPT + Claude | Multi-platform support, auto-detection, empty file cleanup |
| v3 | ChatGPT + Claude + DeepSeek | Model headers, thinking blocks, summaries, reasoning chains |
| **v4** | **ChatGPT + Claude + DeepSeek** | **Batch import, split exports, one vault, chronological filenames and expanded concept tracking** |

Add legacy single-file exports and newer split exports to the same build. Multiple providers get named folders. Year, month and date-first filenames sort chronologically in Obsidian’s A–Z view.

### Version 3 Highlights

#### 🚀 Deepseek Platform Support
- Full support for Deepseek conversation exports
- Handles Deepseek's unique `fragments` message structure (REQUEST, RESPONSE, THINK)
- Auto-detection distinguishes Deepseek from ChatGPT format

#### 🏷️ Model Identification Headers
All exported `.md` and `.txt` files now include a header showing:
```
# Model: gpt-4o / deepseek-chat / Claude
# Title: Conversation Title
# Date: YYYY-MM-DD HH:MM:SS

============================================================
```

**Platform Support:**
- ✅ **ChatGPT**: Extracts `model_slug` from message metadata (e.g., `gpt-4o`, `gpt-5-instant`)
- ✅ **Deepseek**: Extracts `model` field from messages (e.g., `deepseek-chat`, `deepseek-coder`)
- ⚠️ **Claude**: Uses the exported model when present and falls back to "Claude"

#### 🧠 Claude Thinking Block Extraction
- Extracts Claude's internal reasoning/thinking blocks from conversations
- Thinking blocks are marked with `(Thinking)` author suffix in output
- Captures the `thinking` text from `content[*].type='thinking'` blocks
- Works with Claude's extended thinking feature
- Also captures `tool_use` blocks with `(Tool Use)` suffix

#### 📝 Claude Conversation Summaries
- Extracts AI-generated conversation summaries from Claude exports
- Summaries appear in a dedicated section at the top of each conversation file:
```markdown
## Conversation Summary
[Summary text here]

============================================================
```

#### 🔗 Deepseek Reasoning Chain Support
- Extracts `THINK` fragments as reasoning/thinking blocks with `(Thinking)` suffix
- `REQUEST` fragments mapped to user messages
- `RESPONSE` fragments mapped to assistant messages
- Proper handling of Deepseek's `mapping` structure with `fragments` arrays

### Version 2 Highlights

- **Claude Support**: Process Anthropic Claude conversation exports
- **Auto-Detection**: Automatic platform detection based on JSON structure
- **Platform Selection**: Manual override for platform selection (auto/chatgpt/claude)
- **Empty File Cleanup**: Automatically moves 0KB "untitled" files to cleanup folder
- **Improved File Sorting**: Fixed sorting function for date extraction from filenames

---

## Features

*   **Batch import** reads conversation JSONs from files and folders, detects each provider and merges overlapping exports. For a repeated conversation ID within a provider, it keeps the copy with the latest update timestamp.
*   **Model Identification:** Outputs include model headers showing which AI model was used (e.g., `gpt-4o`, `deepseek-chat`, `Claude`).
*   **Thinking Block Extraction:** Captures Claude's extended thinking and DeepSeek's reasoning chains with `(Thinking)` suffix.
*   **Text logs** place individual `.txt` transcripts in `data/`, organised by year and month.
*   **Obsidian Vault Creation:** Automatically generates an Obsidian-ready vault structure:
    *   **Concept Notes:** Creates `.md` files for key concepts identified in conversation titles and recurring through the dialogue (using customizable regex). Includes metadata, evolution trends, related concepts, and links to relevant conversations.
    *   **Conversation Logs:** Creates a matching Markdown transcript in the vault’s `Conversations/` directory and links concept notes to the corresponding paths.
    *   **Maps and dashboards.** Open `Concepts-MOC.md` at the vault root to browse the whole collection. Under `Providers/`, each provider has its own concept notes, MOC, dashboard and recurring-terms report. Both views link to the same transcripts.
    *   **Dataview.** The dashboard calendar places chats on their conversation dates. The concept tables show mentions and first and last mention dates for the collection you are browsing.
    *   **Recurring terms.** Each `Recurring-Terms.md` includes the tracker definitions used for that collection and a complete proposed revision you can copy into the Concept Tracker tab.
*   **Training data.** A mixed build streams the combined dataset and the provider files in `data/ChatGPT/`, `data/Claude/` and `data/DeepSeek/`. Each collection has a `pruned.json`, a `training_data.jsonl` and a chronological `conversation_titles.txt`. The Training Data tab also lets you export JSONL or CSV for one provider or all of them.
*   **Prompt–reply pairs.** All three providers use the same two fields, `instruction` and `response`. Each response joins the public assistant text from one reply. The extractor follows the conversation through thinking, tool calls, tool results and attachment records, using the provider’s reply relationships where available.
*   **Summary notes.** Each Claude conversation with an exported summary also gets a Markdown note under `Providers/Claude/summaries/YYYY/MM-Month/` in the vault. Its filename matches the dated transcript, and the note links back to that conversation. `pruned.json` also keeps the summary once per conversation, including chats with a summary and no training pairs.
*   **Streamlined Workflow:** The process of getting conversation logs into the Obsidian vault is now fully automated within the app.
*   **GUI:** Provides a user-friendly interface built with Tkinter.

## Requirements

*   Python 3.9 or later (tested with 3.11)
*   Tkinter (usually included with standard Python installations)

## How to Use

### Video tutorial for an earlier release

<a href="http://www.youtube.com/watch?feature=player_embedded&v=P8TMdz2KOGI" target="_blank">
  <img src="http://img.youtube.com/vi/P8TMdz2KOGI/0.jpg" alt="tutorial" width="240" height="180" border="10" />
</a>


### Build a v4 vault

1. Double-click `chat-insights-app.py` or run `python chat-insights-app.py`.
2. In **Import & Process**, click **Add JSON Files…** to select several files at once. Click it again to add files from another location, or use **Add Folder…** to include JSONs in a folder and its subfolders. You can mix these choices. The app detects each provider automatically. For a single file you can also select the provider yourself.
3. For **Output Directory**, use the new v4 default (`~/ChatInsights-v4`) or choose another new, empty folder outside any earlier vault and its output directory. v4 also stores its settings in `~/ChatInsights-v4`. The v3.1 default was `~/ChatInsights`. Set any custom speaker names or concept patterns before you build.
4. Click **Build Obsidian Vault** to generate the transcripts, training data, concept notes and dashboard together. **Export Data Only** produces the text logs, title index, structured JSON and JSONL training pairs.
5. Click **Open Obsidian Vault** to locate the generated folder. In Obsidian, choose **Open folder as vault** and select `Obsidian/Concepts` inside the result directory shown in the app.

The first build writes `data/` and, for a vault build, `Obsidian/` directly inside your chosen output directory. When you reuse that v4 output directory, the app writes the next build into the first available numbered subfolder (`ChatInsights 2/`, `ChatInsights 3/`, and so on) if `data/` or `Obsidian/` already exists there.

---

### 📚 Universal Concept Tracker Template

The **Concept Tracker** tab starts with editable topics covering fields such as neurodiversity, mathematics, healthcare, software development, finance, arts and gaming. It matches each conversation’s title and six 1,500-character windows spread from the start to the end of its dialogue, meaning your messages and the replies without thinking, tool output or attachments. In the dialogue, a concept must appear in at least two windows, so a passing mention does not link the chat. A short chat that fits in two windows needs only one mention. The combined report uses all selected providers, and each provider report uses only that provider’s conversations.

Each line defines one concept and its alternatives. Plain terms match whole words without regard to case. Use `|` to separate alternatives, or use a regular expression for more specific matches.

To refine a tracker, open the combined or provider-specific `Recurring-Terms.md`. The first code block contains the active definitions. The second contains a complete tracker you can paste into **Core Concepts to Track** for the next run. The report lists the evidence for additions, including related keywords that recur across distinct titles and recurring two-word subjects found in different contexts. When the titles provide too little evidence, the second block repeats the active tracker.

#### 📌 Starter Template (Edit This!)

The tab already contains the full default list. For a shorter starting point, replace it with this:

```
AI: AI | Artificial Intelligence | GPT | Claude | LLM | Deepseek 
Machine Learning: Machine Learning | ML | Training | Fine-Tuning  
Coding: Python | Script | Code | Programming  
Frameworks: Framework | Architecture | Structure | System  
Optimization: Optimization | Optimizer | Performance | Speed  
Server Tools: Web Server | Hosting | Load Balancer
Mental Health: Mental Health | Depression | Anxiety | Support  
Neurodiversity: Neurodivergent | ADHD | Autism  
Gardening: Garden | Gardening | Horticulture
```

#### 🧠 Tips
- You can add more concepts by following the same pattern:  
  `ConceptName: keyword1 | keyword2 | keyword3`
- Keywords are **case-insensitive**, so don’t worry about capitalization.
- Start a keyword with `~` to match it in titles only. Use this for words that are common in ordinary chat, for example `History: ~history | historical | medieval`. A title such as “History of Rome” still matches, but “check the chat history” in a conversation does not.
- To include another topic, add a line such as `Astronomy: Telescope | Observatory | Stargazing`.
- Be as broad or specific as you want — it’s your knowledge map.

---

## Output Structure

A three-provider build looks like this. Only providers with imported conversations get a folder.

```text
<result directory>/
├── data/
│   ├── ChatGPT/2026/01-January/2026-01-04_09-30-00_01.0001_Garden_planning.txt
│   ├── Claude/2026/01-January/2026-01-12_18-15-00_01.0001_Winter_planting.txt
│   ├── DeepSeek/2026/02-February/2026-02-03_11-00-00_02.0001_Seed_catalogue.txt
│   ├── DeepSeek/pruned.json                ← DeepSeek conversations
│   ├── DeepSeek/training_data.jsonl        ← DeepSeek pairs
│   ├── DeepSeek/conversation_titles.txt    ← DeepSeek title index
│   ├── conversation_titles.txt
│   ├── conversation_excerpts.jsonl     ← dialogue windows used for concept matching
│   ├── pruned.json
│   └── training_data.jsonl
└── Obsidian/
    └── Concepts/                          ← open this folder as the vault
        ├── Conversations/
        │   ├── ChatGPT/2026/01-January/2026-01-04_09-30-00_01.0001_Garden_planning.md
        │   ├── Claude/2026/01-January/2026-01-12_18-15-00_01.0001_Winter_planting.md
        │   └── DeepSeek/2026/02-February/2026-02-03_11-00-00_02.0001_Seed_catalogue.md
        ├── Concepts-MOC.md
        ├── Concept-Dashboard.md
        ├── Recurring-Terms.md
        ├── Providers/
        │   ├── ChatGPT/                    ← concept notes, MOC, dashboard and terms
        │   ├── Claude/
        │   │   └── summaries/2026/01-January/2026-01-12_18-15-00_01.0001_Winter_planting.md
        │   └── DeepSeek/
        └── …                              matched concept notes
```

With a single provider, the year sits directly under `Conversations/`, for example `Conversations/2026/01-January/`. The text logs mirror the same layout under `data/`.

The filename starts with the conversation’s UTC creation date and time (`YYYY-MM-DD_HH-MM-SS`). The update timestamp supplies the date when creation time is unavailable. The next field counts conversations within each provider and calendar month. January starts at `01.0001` and continues with `01.0002`. February starts at `02.0001`. Choose alphabetical order in Obsidian’s file explorer to see chats in chronological order.

On Windows, the title part of the filename is shortened when needed to keep every note within the 260-character path limit. The full title stays in the transcript header. Choose an output folder with a short path, such as the default, to keep titles intact.

---

- If you have a lot of notes, you may want to follow this [fix for the Obsidian graph](https://www.reddit.com/r/ObsidianMD/comments/16hvjiy/fix_for_a_slow_obsidian_graph_view/)
- To take this further, use the Obsidian plugin [AI Tagger Universe](https://github.com/niehu2018/obsidian-ai-tagger-universe). I recommend [Gemma3 on Ollama 1b version](https://ollama.com/library/gemma3) as the model for super fast tagging.

---

## Supported Platforms

| Provider | Supported JSON exports |
|----------|------------------------|
| ChatGPT | Original `conversations.json` and numbered `conversations-*.json` parts containing message mappings. Includes typed text and any voice transcriptions stored in the JSON. |
| Claude | Original `conversations.json` and multipart files such as `claude_conversations_part_1.json`. Reads chat messages, summaries, thinking, tool-use blocks and exported attachment text. Attachment text gets its own labelled block in the transcript. |
| DeepSeek | Legacy exports containing message mappings and newer individual files under `chat_sessions/` containing message lists. Selecting `chat_session_index.json` also includes the JSON session files in the neighbouring `chat_sessions/` folder. |

Extract provider archives before selecting them. Files can have custom names. The process log counts skipped metadata files and conversation records without readable content or a usable date. JSON files inside a selected folder that cannot be read as an export, such as settings files with comments, are skipped and named in the log.

---

## Known Limitations

### Claude Exports
- The transcript shows “Claude” when the export omits the model name.
- **Thinking Block Availability**: Thinking blocks only appear if the user had extended thinking enabled during the conversation.

### ChatGPT Exports
- Model slug depends on OpenAI including it in the export (generally reliable)

### DeepSeek Exports
- Model field depends on DeepSeek including it in the export (generally reliable)
- DeepSeek text and reasoning are read from message fragments.

### General
- Very large exports (500MB+) may be slow to process
- Batch import reads source conversations incrementally and uses temporary disk space in the selected output directory.

---

## License

**License Change: 2nd December 2025**

As of 2nd December 2025, ChatInsights is licensed under the **GNU General Public License v3.0**.

If you downloaded ChatInsights (v1 or v2) prior to this date, those copies remain covered under the MIT License that was included at the time. All I ask is that you follow the MIT agreement and credit me.

All downloads from 2nd December 2025 onwards, including all versions in this repository, are licensed under GPLv3. This means any derivative works must also be open source under GPLv3.

See the [LICENSE](LICENSE) file for full terms.

---

## Credits

- **Original Application (v1)**: Eden_Eldith (P.C O'Brien) & The Claude 3 Models
- **v2 & v3 Enhancements**: GitHub Copilot (Claude Opus 4.5)
- **December 2025**
- **v4 Improvements**: OpenAI Codex (GPT-6.2 Astra), November 2026
