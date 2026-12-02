# AgentSims

A Python framework for time-stepped multi-agent simulations with role cards,
agent memory, replaceable LLM backends, adaptive retrieval, SQLite persistence,
and terminal replay. Requires Python 3.10 or later.

Source: <https://github.com/muyuhuatang/agentsims>

From a source checkout, install with:

```sh
git clone https://github.com/muyuhuatang/agentsims.git
cd agentsims
python -m pip install -e ./packages/agentsims
```

An Anthropic API key is required for the default backend. Custom `BaseLLM`
implementations can run locally. The repository includes an offline smoke
example, four scenario scripts, four notebooks, a cookbook, and a read-only
FastAPI demo. See the repository README for setup and validation commands.

The examples are synthetic simulations, not forecasts. Live LLM and retrieval
calls may incur provider charges; the source's cost tables are estimates.

MIT license; see LICENSE.
