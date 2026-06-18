# cache/

响应缓存占位目录。后续在此实现 KV 缓存（按 `model + messages hash` 做 key），包在 `LLMClient.chat` 外层，命中即直接返回避免重复调 LLM。
