"""The Claude models every 10x tool uses. One list, copied into each tool.

The rule: the cheapest current model sorts and filters, Sonnet writes anything
a person reads.

Don't edit a copy. The original lives in the ai-usage repo: change it there,
then follow "Changing the Claude models" in that repo's README.
"""
SORTING = "claude-haiku-5-5"
WRITING = "claude-sonnet-5-6"
