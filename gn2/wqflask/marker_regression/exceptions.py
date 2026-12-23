# Copyright (C) 2022 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac

"""Mapping Exception classes."""

class NoMappingResultsError(Exception):
    "Exception to raise if no results are computed."

    def __init__(self, trait, dataset, mapping_method, detail=None):
        self.trait = trait
        self.dataset = dataset
        self.mapping_method = mapping_method
        # What the tool left behind, when it left anything: a person reading the
        # page can tell "the tool never ran" from "it ran and wrote a file the
        # parser could not read".
        self.detail = detail
        self.message = (
            f"The mapping of trait '{trait}' from dataset '{dataset}' using "
            f"the '{mapping_method}' mapping method returned no results.")
        # Only the message: extra args end up in str(exception), which is what
        # the error page shows, and a tuple of the arguments is not an error
        # message ("(\"The mapping of trait ... returned no results.\",
        # '1427571_at', 'gemma')").
        super().__init__(self.message)
