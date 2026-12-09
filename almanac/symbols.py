from typing import Mapping


def projectx_to_cme(contract_id: str, root_map: Mapping[str, str]) -> str:
    """
    Convert a ProjectX contract id to the CME symbol used in Databento data,
    e.g. CON.F.US.MNQ.U26 -> MNQU6 and (with root_map {"CLE": "CL"})
    CON.F.US.CLE.U26 -> CLU6.
    """
    parts = contract_id.split(".")
    if len(parts) != 5 or parts[0] != "CON":
        raise ValueError(f"Unrecognized ProjectX contract id: {contract_id}")

    root, expiry = parts[3], parts[4]
    if len(expiry) != 3 or not expiry[1:].isdigit():
        raise ValueError(f"Unrecognized ProjectX expiry in contract id: {contract_id}")

    month, year = expiry[0], expiry[2]
    return f"{root_map.get(root, root)}{month}{year}"
