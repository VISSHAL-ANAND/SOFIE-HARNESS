"""Optional local resource profile for the existing ProductController.

Counts provider request admissions as model steps, and validated tool-call
slots before releasing a response. Neither is a claim of actual native tool
execution or provider billing. No timer thread, new scheduler or quota store.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class ResourceLimits:
    model_steps:int
    tool_slots:int
    elapsed_ms:int
    hard_provider_tokens:int|None=None
    def __post_init__(self):
        for value,ceiling in ((self.model_steps,128),(self.tool_slots,1024),(self.elapsed_ms,3600000)):
            if type(value) is not int or not 1<=value<=ceiling:
                raise ValueError("unqualified resource limit")
        if self.hard_provider_tokens is not None:
            raise ValueError("hard provider token limit is unqualified")
    def receipt(self):
        return {"model_steps":self.model_steps,"tool_slots":self.tool_slots,
                "elapsed_ms":self.elapsed_ms,"hard_provider_tokens":None}
