import json, hashlib, time
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
acct = w3.eth.account.from_key(open(".key").read().strip())
info = json.load(open("build/contract.json"))
c = w3.eth.contract(address=info["address"], abi=info["abi"])

def send(fn):
    tx = fn.build_transaction({"from": acct.address,
        "nonce": w3.eth.get_transaction_count(acct.address),
        "gas": 200_000, "gasPrice": w3.eth.gas_price, "chainId": w3.eth.chain_id})
    t0 = time.time()
    h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    r = w3.eth.wait_for_transaction_receipt(h, timeout=120)
    return r, time.time() - t0

sha = lambda b: hashlib.sha256(b).digest()
def merkle(leaves):
    while len(leaves) > 1:
        if len(leaves) % 2: leaves.append(leaves[-1])
        leaves = [sha(leaves[i] + leaves[i+1]) for i in range(0, len(leaves), 2)]
    return leaves[0]

stamp = str(time.time()).encode()
events = [b"test-event-%d-" % i + stamp for i in range(10)]
root = merkle([sha(e) for e in events])
r, dt = send(c.functions.anchor(root, 0, 10, 1))
print("STANDARD  status=%d  gas=%d  block=%d  latency=%.2fs" % (r.status, r.gasUsed, r.blockNumber, dt))

h1 = sha(b"single-event-" + stamp)
r, dt = send(c.functions.anchor(h1, 1, 1, 11))
print("THREAT    status=%d  gas=%d  block=%d  latency=%.2fs" % (r.status, r.gasUsed, r.blockNumber, dt))

print("verify(root)       ->", c.functions.verify(root).call())
print("verify(event hash) ->", c.functions.verify(h1).call())
print("verify(TAMPERED)   ->", c.functions.verify(sha(b"tampered")).call()[0], "(must be False)")
print("anchorCount        ->", c.functions.anchorCount().call())
