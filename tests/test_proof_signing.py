"""
The off-chain signer against the digest published in the README.

The README shows the EIP-712 digest that the deployed contract returns from
hashProof for one fixed set of inputs. The contract tests pin the Solidity side
of that encoding. This pins the Python side: the bridge has to sign exactly that
digest, or every proof it submits would recover to the wrong address.

No RPC and no contract call take part. The test builds the bridge without its
constructor and hands it two things directly: the chain id, which it normally
asks the RPC for, and the contract address, which it normally takes from
POK_CONTRACT_ADDRESS.
"""

from types import SimpleNamespace

from eth_account import Account
from web3 import Web3

from blockchain.chain import BlockchainBridge, learner_address

# From the README, "Deployed contract"
DEPLOYED_CONTRACT = "0x048cC739CF53eCE45d325E142D20e476CD2e4A03"
SEPOLIA_CHAIN_ID = 11155111
README_DIGEST = "0x1339757fcd033c7f061f011e05dac03f440cabb9bf85063706fc2849812660d7"

# A throwaway key that guards nothing: the 0xA11CE that
# contracts/test/Eip712Interop.t.sol signs with, padded to 32 bytes.
TEST_KEY = "0x" + "a11ce".rjust(64, "0")

# The same inputs as the cast call in the README
LEARNER = Web3.to_checksum_address("0x" + "33" * 20)
LESSON_HASH = Web3.keccak(text="lesson")
SESSION_HASH = Web3.keccak(text="session")


def make_bridge(chain_id=SEPOLIA_CHAIN_ID, contract=DEPLOYED_CONTRACT) -> BlockchainBridge:
    bridge = object.__new__(BlockchainBridge)   # skips __init__, which needs an RPC and the ABI
    bridge.w3 = SimpleNamespace(eth=SimpleNamespace(chain_id=chain_id))
    bridge.contract = SimpleNamespace(address=contract)
    bridge.account = Account.from_key(TEST_KEY)
    return bridge


def signed_the_readme_digest(bridge: BlockchainBridge, signature: bytes) -> bool:
    """Recover the signer from the published digest, which is what the contract does."""
    # _recover_hash is eth-account's own name for recovering from a raw hash
    return Account._recover_hash(README_DIGEST, signature=signature) == bridge.account.address


def test_the_bridge_signs_the_digest_the_readme_publishes():
    bridge = make_bridge()

    signature = bridge._sign_attestation(LEARNER, LESSON_HASH, 3, 2, SESSION_HASH)

    assert len(signature) == 65   # r, s and v packed, the layout submitProof takes
    assert signed_the_readme_digest(bridge, signature)


def test_changing_any_signed_field_gives_a_different_digest():
    bridge = make_bridge()
    changed = [
        (Web3.to_checksum_address("0x" + "44" * 20), LESSON_HASH, 3, 2, SESSION_HASH),
        (LEARNER, Web3.keccak(text="another lesson"), 3, 2, SESSION_HASH),
        (LEARNER, LESSON_HASH, 4, 2, SESSION_HASH),
        (LEARNER, LESSON_HASH, 3, 1, SESSION_HASH),
        (LEARNER, LESSON_HASH, 3, 2, Web3.keccak(text="another session")),
    ]

    for fields in changed:
        assert not signed_the_readme_digest(bridge, bridge._sign_attestation(*fields))


def test_a_signature_is_bound_to_one_chain_and_one_contract():
    fields = (LEARNER, LESSON_HASH, 3, 2, SESSION_HASH)

    mainnet = make_bridge(chain_id=1)
    assert not signed_the_readme_digest(mainnet, mainnet._sign_attestation(*fields))

    elsewhere = make_bridge(contract=Web3.to_checksum_address("0x" + "55" * 20))
    assert not signed_the_readme_digest(elsewhere, elsewhere._sign_attestation(*fields))


def test_a_learner_address_is_fixed_and_separate_per_user():
    # pinned on purpose: a learner's history on-chain sits under this address,
    # so a change to how it is derived would cut every learner off from theirs
    assert learner_address("42") == "0xC58588633d8287E731a611DF61eb042D6CaEe58d"
    assert learner_address("43") != learner_address("42")


def test_every_proof_in_a_session_gets_its_own_session_id():
    bridge = make_bridge()
    sent = []
    bridge.submit_proof = lambda **proof: sent.append(proof) or "0xhash"

    # the same card twice in one session, which a review session can produce
    results = [
        {"lesson_id": "lesson-01-extraction-and-strength-1", "score": 2, "level": 1},
        {"lesson_id": "lesson-01-extraction-and-strength-1", "score": 3, "level": 1},
    ]
    hashes = bridge.submit_session_proofs(results, ["first question", "second question"], user_id="42")

    assert hashes == ["0xhash", "0xhash"]
    # the contract accepts a session id once, so a repeated id would lose the second proof
    assert len({proof["session_id"] for proof in sent}) == 2
    assert {proof["learner"] for proof in sent} == {learner_address("42")}


def test_a_failed_proof_does_not_stop_the_later_proofs_and_is_missing_from_the_hashes(capsys):
    bridge = make_bridge()
    attempted = []

    def submit_proof(**proof):
        attempted.append(proof["lesson_id"])
        if proof["lesson_id"] == "lesson-b":
            raise ConnectionError("RPC unreachable")   # stands in for the node, no network
        return f"0xhash-{proof['lesson_id']}"

    bridge.submit_proof = submit_proof
    results = [
        {"lesson_id": "lesson-a", "score": 3, "level": 1},
        {"lesson_id": "lesson-b", "score": 2, "level": 1},
        {"lesson_id": "lesson-c", "score": 4, "level": 2},
    ]
    hashes = bridge.submit_session_proofs(results, ["q1", "q2", "q3"], user_id="42")

    # the bridge goes on after the failure: the third proof is still sent
    assert attempted == ["lesson-a", "lesson-b", "lesson-c"]
    # what the caller learns: one hash for each proof that was written, in order
    assert hashes == ["0xhash-lesson-a", "0xhash-lesson-c"]
    # what the caller does not learn from the hashes: which proof failed. The bridge only prints it
    assert "Failed to submit proof for lesson-b: RPC unreachable" in capsys.readouterr().out
