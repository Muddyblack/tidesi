import QtQuick
import QtTest
import "../hosts/kde/contents/ui" as T

TestCase {
    name: "PlasmaStream"
    T.PlasmaRunner {
        id: runner
        streamVisible: false
        cleaned: true
    }
    property var lines: []
    property string result: ""
    function done(out, err, code) {
        result = out;
    }
    function line(s) {
        lines = lines.concat([s]);
    }
    function test_visibility() {
        runner.run(["printf", "closed"], done, line);
        tryCompare(this, "result", "closed");
        compare(runner.jobCount, 1);
        compare(runner.pollCount, 0);
        runner.streamVisible = true;
        runner.run(["sh", "-c", "echo 'ü🙂'; sleep 1.2; echo '東京'; sleep 1.3; echo final"], done, line);
        tryCompare(this, "result", "ü🙂\n東京\nfinal\n", 7500);
        compare(lines, ["ü🙂", "東京"]);
    }
}
