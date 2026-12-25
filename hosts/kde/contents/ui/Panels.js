.pragma library

// Each placement owns its pins and popup. The first live panel owns polling.
var members = [];

function join(panel) {
    members.push(panel);
    panel.usageOwner = members.length > 1 ? members[0] : null;
    const owner = members[0];
    owner.usagePeers = members.slice();
    if (owner !== panel && owner.providerDefaultsReady) {
        panel.syncPanel();
        if (owner.latestUsage)
            panel.applySnapshot(owner.latestUsage, !owner.liveSnapshotSeen);
    }
}

function leave(panel) {
    const index = members.indexOf(panel);
    if (index < 0)
        return;
    members.splice(index, 1);
    if (!members.length)
        return;
    const owner = members[0];
    owner.usagePeers = members.slice();
    if (index === 0) {
        for (const peer of members)
            peer.usageOwner = peer === owner ? null : owner;
        owner.resetHistoryStore(panel.usageHistory);
        owner.backend.history("recall", "");
        owner.backend.history("autoload", "");
        if (owner.providerDefaultsReady)
            owner.refresh();
        else
            owner.loadPanelSettings();
    }
}
