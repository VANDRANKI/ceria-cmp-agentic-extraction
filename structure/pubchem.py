"""Chemical identity check against PubChem.

Each distinct chemical name is looked up by name through the PubChem PUG REST service, and
the compound identifier and molecular formula are recorded for the curator. PubChem supplies
identity information; the role of a reagent and its hydration are taken from the source.
Replies are cached so that each name is requested once.
"""

from pathlib import Path
from urllib.parse import quote

from common.io import read_json, write_json
from common.services import get_json

PUG_NAME = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{}/property/"
            "MolecularFormula,MolecularWeight,IUPACName/JSON")


class PubChemCache:
    """Name lookups stored in a JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self.entries = read_json(path) if path.is_file() else {}

    def lookup(self, name: str) -> dict | None:
        """Return cid, formula, weight and IUPAC name for a chemical name, or None."""
        key = name.strip()
        if key not in self.entries:
            reply = get_json(PUG_NAME.format(quote(key, safe="")))
            properties = (reply or {}).get("PropertyTable", {}).get("Properties", [])
            self.entries[key] = {"cid": properties[0].get("CID"),
                                 "formula": properties[0].get("MolecularFormula"),
                                 "weight": properties[0].get("MolecularWeight"),
                                 "iupac_name": properties[0].get("IUPACName")} if properties else None
        return self.entries[key]

    def save(self) -> None:
        write_json(self.path, self.entries)
