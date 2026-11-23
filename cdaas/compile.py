import json, solcx
src = open("contracts/Anchor.sol").read()
out = solcx.compile_standard({
    "language": "Solidity",
    "sources": {"Anchor.sol": {"content": src}},
    "settings": {"optimizer": {"enabled": True, "runs": 200},
                 "evmVersion": "london",
                 "outputSelection": {"*": {"*": ["abi", "evm.bytecode.object"]}}},
}, solc_version="0.8.24")
c = out["contracts"]["Anchor.sol"]["Anchor"]
json.dump({"abi": c["abi"], "bytecode": "0x" + c["evm"]["bytecode"]["object"]},
          open("build/Anchor.json", "w"), indent=2)
print("compiled OK, bytecode size:", len(c["evm"]["bytecode"]["object"]) // 2, "bytes")
