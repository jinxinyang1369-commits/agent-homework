# memory/

多轮上下文占位目录。后续在此定义 `MemoryStore` 协议（in-memory / Redis / DB 实现），`SimpleAgent.arun` 按 `thread_id` 从中 load 历史 messages 后拼接，再把新一轮 AI 回复 save 回去。
