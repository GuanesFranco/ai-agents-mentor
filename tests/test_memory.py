from agents_mentor.memory.strategies import BufferMemory, SessionStore, SummaryMemory, VectorMemory


async def test_buffer_keeps_only_last_n_turns():
    m = BufferMemory(max_turns=2)
    for i in range(5):
        await m.add_turn(f"q{i}", f"a{i}")
    ctx = await m.context("x")
    assert [x.content for x in ctx] == ["q3", "a3", "q4", "a4"]
    assert m.turn_count() == 5
    m.clear()
    assert m.turn_count() == 0
    assert await m.context("x") == []


async def test_summary_triggers_llm_and_compacts(fake_llm):
    fake_llm.reply = "resumen generado"
    m = SummaryMemory(fake_llm, keep_turns=1, summarize_every=3)
    for i in range(3):
        await m.add_turn(f"q{i}", f"a{i}")
    assert len(fake_llm.calls) == 1
    ctx = await m.context("x")
    assert ctx[0].role == "system" and "resumen generado" in ctx[0].content
    assert [x.content for x in ctx[1:]] == ["q2", "a2"]
    assert m.turn_count() == 3
    m.clear()
    assert m.turn_count() == 0
    assert m.summary == ""


async def test_vector_memory_recalls_relevant_turn(chroma_client, embedder):
    m = VectorMemory(chroma_client, embedder, "sess-1", k=1)
    await m.add_turn("explicame mcp model context protocol", "conecta herramientas y recursos con agentes")
    await m.add_turn("qué es progressive disclosure en skills", "carga metadatos primero y el detalle a demanda")
    await m.add_turn("hola", "hola!")
    ctx = await m.context("mcp model context protocol herramientas")
    texts = " ".join(x.content for x in ctx)
    assert "mcp" in texts  # recuperado por similitud
    assert ctx[-2].content == "hola"  # y el último turno se conserva


async def test_vector_memory_clear_and_reuse_without_id_collision(chroma_client, embedder):
    m = VectorMemory(chroma_client, embedder, "sess-reset", k=2)
    await m.add_turn("pregunta vieja sobre subagentes", "respuesta vieja")
    assert m.turn_count() == 1
    m.clear()
    assert m.turn_count() == 0
    assert await m.context("subagentes") == []

    # Reutilizar la misma sesión no debe chocar IDs ni recordar turnos previos
    m2 = VectorMemory(chroma_client, embedder, "sess-reset", k=2)
    await m2.add_turn("pregunta nueva sobre evals", "respuesta nueva")
    assert m2.turn_count() == 1
    ctx = await m2.context("subagentes")
    assert all("subagentes" not in msg.content for msg in ctx)
    assert any("evals" in msg.content for msg in ctx)


async def test_sessions_are_isolated_and_switch_strategy(chroma_client, embedder):
    def factory(sid: str, strategy: str):
        if strategy == "vector":
            return VectorMemory(chroma_client, embedder, sid, k=2)
        return BufferMemory(3)

    store = SessionStore(factory, default_strategy="buffer")
    await store.get("a").add_turn("q", "a")
    assert await store.get("b").context("x") == []
    assert store.info("a") == ("buffer", 1)

    vec = store.get("a", "vector")
    assert vec.strategy == "vector"
    assert store.info("a") == ("vector", 0)
    await vec.add_turn("q2", "a2")
    assert store.info("a") == ("vector", 1)

    store.reset("a")
    assert store.info("a") == ("buffer", 0)
    assert await store.get("a").context("x") == []


async def test_session_store_evicts_oldest_when_capped():
    evicted = []
    store = SessionStore(lambda sid, strat: BufferMemory(2), max_sessions=2, on_reset=evicted.append)
    await store.get("s1").add_turn("q1", "a1")
    await store.get("s2").add_turn("q2", "a2")
    await store.get("s3").add_turn("q3", "a3")
    assert evicted == ["s1"]
    assert store.info("s1") == ("buffer", 0)
    assert store.info("s2") == ("buffer", 1)
    assert store.info("s3") == ("buffer", 1)
