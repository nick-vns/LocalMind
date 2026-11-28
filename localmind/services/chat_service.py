def build_context(config, history, memories):
    """Build a bounded contiguous history, preserving the newest prompt in full."""
    sections = [config.system_prompt.strip()]
    if memories:
        entries = "\n".join(f"- {item['content']}" for item in memories)
        sections.append(f"<personal_memory>\n{entries}\n</personal_memory>")
    system = "\n\n".join(section for section in sections if section)

    if not history or history[-1]["role"] != "user":
        raise ValueError("A user message is required to generate a reply.")
    newest = history[-1]
    budget = config.prompt_char_limit - len(system) - len(newest["content"])
    if budget < 0:
        adjustment = ("Shorten them to fit the Low Memory Mode budget." if config.low_memory else
                      "Shorten them or increase the context character limit in Settings.")
        raise ValueError(
            "Your instructions, enabled memory, and latest message exceed the context limit. "
            + adjustment
        )

    recent = [{"role": "user", "content": newest["content"]}]
    for row in reversed(history[:-1]):
        if len(recent) >= config.context_messages or len(row["content"]) > budget:
            break
        recent.append({"role": row["role"], "content": row["content"]})
        budget -= len(row["content"])
    recent.reverse()
    if recent[0]["role"] == "assistant":
        recent.pop(0)
    return ([{"role": "system", "content": system}] if system else []) + recent
