// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

contract Anchor {
    struct Record {
        uint64 blockNumber;
        uint64 timestamp;
        uint64 firstEventId;
        uint32 eventCount;
        uint8  mode;          // 0 = STANDARD (Merkle root of 10 events), 1 = THREAT (single event)
    }

    address public owner;
    uint256 public anchorCount;
    mapping(address => bool) public writers;
    mapping(bytes32 => Record) private records;

    event Anchored(uint256 indexed seq, bytes32 indexed root, uint8 mode,
                   uint32 eventCount, uint64 firstEventId, uint256 timestamp);

    modifier onlyOwner()  { require(msg.sender == owner, "not owner"); _; }
    modifier onlyWriter() { require(writers[msg.sender], "not writer"); _; }

    constructor() { owner = msg.sender; writers[msg.sender] = true; }

    function setWriter(address w, bool allowed) external onlyOwner { writers[w] = allowed; }

    function anchor(bytes32 root, uint8 mode, uint32 eventCount, uint64 firstEventId)
        external onlyWriter
    {
        require(root != bytes32(0), "empty root");
        require(mode <= 1, "bad mode");
        require(eventCount > 0, "no events");
        require(records[root].blockNumber == 0, "already anchored");   // write-once
        records[root] = Record(uint64(block.number), uint64(block.timestamp),
                               firstEventId, eventCount, mode);
        unchecked { anchorCount++; }
        emit Anchored(anchorCount, root, mode, eventCount, firstEventId, block.timestamp);
    }

    function verify(bytes32 root) external view
        returns (bool exists, uint64 blockNumber, uint64 timestamp,
                 uint64 firstEventId, uint32 eventCount, uint8 mode)
    {
        Record memory r = records[root];
        return (r.blockNumber != 0, r.blockNumber, r.timestamp,
                r.firstEventId, r.eventCount, r.mode);
    }
}
