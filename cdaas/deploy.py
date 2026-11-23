import json, time
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
assert w3.is_connected(), "no connection to Besu"

acct = w3.eth.account.from_key(open(".key").read().strip())
art = json.load(open("build/Anchor.json"))
Anchor = w3.eth.contract(abi=art["abi"], bytecode=art["bytecode"])
tx = Anchor.constructor().build_transaction({
    "from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address),
    "gas": 1_500_000, "gasPrice": w3.eth.gas_price, "chainId": w3.eth.chain_id})
t0 = time.time()
tx_hash = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
rcpt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
dt = time.time() - t0

print("status       :", rcpt.status, "(1 = OK)")
print("contract     :", rcpt.contractAddress)
print("block        :", rcpt.blockNumber)
print("gasUsed      :", rcpt.gasUsed)
print("confirmed in : %.2f s" % dt)
json.dump({"address": rcpt.contractAddress, "abi": art["abi"],
           "deployBlock": rcpt.blockNumber, "gasUsed": rcpt.gasUsed,
           "deployTx": tx_hash.hex()}, open("build/contract.json", "w"), indent=2)
print("saved build/contract.json")
