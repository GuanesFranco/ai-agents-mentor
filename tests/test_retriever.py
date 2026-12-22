import chromadb

from agents_mentor.retrieval.retriever import BM25, Retriever, expand_acronyms, normalize, tokenize


def test_normalize_strips_accents_and_lowercases():
    assert normalize("Evaluación y Orquestación") == "evaluacion y orquestacion"


def test_expand_acronyms_enriches_domain_terms():
    expanded = expand_acronyms("¿Qué es MCP y cómo funciona?")
    assert "Model Context Protocol" in expanded
    assert expand_acronyms("¿Cuál es la capital de Francia?") == "¿Cuál es la capital de Francia?"


def test_tokenize_expands_spanish_glossary_to_english():
    toks = tokenize("¿Cómo diseñar herramientas y memoria persistente para agentes?", expand=True)
    assert "tools" in toks
    assert "memory" in toks
    assert "agents" in toks
    assert "persistent" in toks


def test_bm25_ranks_exact_acronym_match_first():
    docs = [
        tokenize("general overview of software deployment pipelines"),
        tokenize("MCP Model Context Protocol connects host client and server tools"),
        tokenize("SKILL.md Agent Skills progressive disclosure instructions scripts"),
    ]
    bm25 = BM25(docs)
    mcp_scores = bm25.scores(tokenize("MCP", expand=True))
    skill_scores = bm25.scores(tokenize("SKILL.md", expand=True))
    assert mcp_scores.argmax() == 1
    assert skill_scores.argmax() == 2


def test_retriever_empty_collection_returns_empty_list(embedder):
    client = chromadb.EphemeralClient()
    col = client.get_or_create_collection("empty_docs", metadata={"hnsw:space": "cosine"})
    r = Retriever(col, embedder, top_k=3, min_relevance=0.25)
    assert r.search("¿Qué significa AAA?") == []


def test_retriever_filters_below_threshold_and_ranks_hybrid(embedder):
    client = chromadb.EphemeralClient()
    col = client.get_or_create_collection("hybrid_docs", metadata={"hnsw:space": "cosine"})
    docs = [
        ("Agent Skills SKILL.md progressive disclosure frontmatter scripts references", "AgentSkills_Specification", 1),
        ("General overview of project structure and documentation conventions", "AgentsMD_InstructionsStandard", 2),
    ]
    col.add(
        ids=["1", "2"],
        documents=[d[0] for d in docs],
        embeddings=embedder.embed([d[0] for d in docs]),
        metadatas=[{"source": d[1], "page": d[2]} for d in docs],
    )
    r = Retriever(col, embedder, top_k=3, min_relevance=0.2)
    hits = r.search("SKILL.md progressive disclosure scripts")
    assert len(hits) >= 1
    assert hits[0].chunk.source == "AgentSkills_Specification"
    assert r.search("qqqq zzzz xyzzy") == []
