# Ways to structure what an agent should know

Collected on 24 December 2026 while choosing the arms. "Idea" and "What sets it apart" repeat the claims of the authors; the study
tests only what the last column names. The paper cites the same sources with their results.

| Approach | Idea | What sets it apart (USP) | In this study |
| --- | --- | --- | --- |
| Raw files and a shell | the agent searches the originals itself | nothing to maintain; an agent with nothing but files reached [74% on LoCoMo](https://www.letta.com/blog/benchmarking-ai-agent-memory/) | `R0` |
| Passage search (BM25) | an index returns the passages that match best | needs no model, neither to build nor to search | `R2` |
| [Contextual retrieval](https://www.anthropic.com/research/contextual-retrieval) | a model writes a sentence of context in front of every passage | repairs passages that say nothing on their own | `C1`, without the embedding half |
| Memory file | one file of notes that grows | the simplest curation; one read shows everything | `M1`, own instructions |
| [LLM wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) | an agent writes and maintains linked pages | knowledge is worked out once and kept current | `W1` ([obsidian-wiki](https://pypi.org/project/obsidian-wiki)) and `W2` (own design) |
| [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format) | Markdown files with YAML front matter in a common format | the same bundle works in different tools | `O1`, with its official skills |
| [ICM](https://arxiv.org/abs/2603.16021) | numbered folders are the stages of a pipeline | the process is visible in the file system | `I1`, set up by its method and with its scripts |
| Temporal graph ([Zep](https://arxiv.org/abs/2501.13956), Graphiti) | facts are edges with a period in which they hold | knows when something was true | `T1`, the schema and extraction rules in SQLite, not the product |
| Pages, notes, journal, table, fact base | the same facts in five layouts | separates the layout from the quality of filing | `L1` to `L5`, written by a program |
| Everything in the prompt | no store and no search | cannot miss a document | planned as a control on two worlds, dropped when the budget ran out ([amendment 14](../PREREGISTRATION.md#amendments)) |
| [qmd](https://github.com/tobi/qmd) | keyword and vector search with local models | good ranking without a cloud service | checked, not run: open advisories in a dependency ([security review](security-review.md)) |
| [Mem0](https://arxiv.org/abs/2504.19413) | a model extracts memories from every exchange and updates them | made for assistants that talk with one person | not run: needs a vector store and its own service; `T1` covers extracted facts |
| [A-MEM](https://arxiv.org/abs/2502.12110) | every memory becomes a note that links itself to related ones | links arise without a plan | not run: needs embeddings; `W1` and `W2` cover linked pages |
| [HippoRAG 2](https://arxiv.org/abs/2502.14802) | a graph guides the search over passages | connects facts from different documents | not run: needs embeddings and a pipeline of its own |
| [ACE](https://arxiv.org/abs/2510.04618) | a context grows by small additions instead of being rewritten | protects details from wearing away | not run: it collects strategies, not facts about the world |

The gaps matter for reading the results: no arm uses embeddings, and no arm runs a memory product as its vendor ships it.
