import QtQuick
import QtTest
import "../ui"
import "../hosts/kde/contents/ui/Panels.js" as Panels

TestCase {
    id: suite
    name: "PanelSharing"
    property int polls: 0
    property int historyLoads: 0
    property int reads: 0

    Component {
        id: placement
        AppState {
            id: app
            joinPanels: Panels.join
            leavePanels: Panels.leave
            backend: CommandBackend {
                configPath: "/fixture/settings"
                assetsDir: "/fixture"
                translateDir: "/fixture"
                toolsDir: "/fixture"
                refreshTarget: app.usageOwner ? app.usageOwner.backend : null
                runner: QtObject {
                    function run(argv, callback) {
                        let output = "";
                        if (argv.includes("--all")) {
                            suite.polls++;
                            output = JSON.stringify({
                                providers: [],
                                updatedAt: suite.polls
                            });
                        } else if (argv.includes("autoload")) {
                            suite.historyLoads++;
                            output = '{"data":[]}';
                        } else if (argv[2].startsWith("cat ")) {
                            suite.reads++;
                            output = '{"providerDefaultsApplied":true}';
                        }
                        Qt.callLater(() => callback(output, "", 0));
                    }
                }
            }
        }
    }

    function test_sharedRefreshAndHandoff() {
        const panels = [];
        for (let i = 0; i < 4; ++i)
            panels.push(createTemporaryObject(placement, suite));
        tryCompare(panels[0], "updatedAt", 1);
        for (const panel of panels)
            compare(panel.updatedAt, 1);
        compare(reads, 1);
        compare(historyLoads, 1);
        compare(polls, 1);
        verify(panels[3].providerDefaultsReady);
        panels[3].refresh();
        tryCompare(panels[1], "updatedAt", 2);
        compare(polls, 2);
        const late = createTemporaryObject(placement, suite);
        compare(late.updatedAt, 2);
        compare(polls, 2);
        panels[3].clearHistory();
        tryVerify(() => panels[3].historyMsg !== "");
        compare(panels[3].historyMsg, panels[0].historyMsg);
        panels[0].destroy();
        tryCompare(panels[1], "updatedAt", 3);
        compare(panels[3].updatedAt, 3);
        compare(polls, 3);
        compare(reads, 1);
    }
}
