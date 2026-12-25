"""Adapt OrangeFox 12.1 to the RS4: per-slot reflash and flashlight."""
from pathlib import Path

ROOT = Path("bootable/recovery")
MARK = "// S666LN: "
CHANGES = (
    ("twrpRepacker.cpp", "#include <string>\n", "#include <string>\n#include <sstream>  " + MARK + "reflash\n"),
    ("twrpRepacker.cpp", "bool twrpRepacker::Flash_Current_Twrp() {\n",
     """bool twrpRepacker::Flash_Current_Twrp() {
	// S666LN: every slot has the kernel modules of its own ROM in vendor_boot.
	// Replace only the recovery fragment of the slot that boots next.
	{
		std::string output, line;
		PartitionManager.Unlock_Block_Partitions();
		int status = TWFunc::Exec_Cmd("/system/bin/rs4-fox reflash", output, true);
		std::istringstream lines(output);
		while (std::getline(lines, line))
			gui_print("%s\\n", line.c_str());
		if (status != 0)
			LOGERR("OrangeFox was not reflashed\\n");
		return status == 0;
	}

"""),
    ("gui/action.cpp", """    if (enable_flash == "1") {
""", """    if (enable_flash == "1") {
		// S666LN: the light has no LED class node.
		{
			bool on = DataManager::GetIntValue("of_flash_on") == 1;
			if (TWFunc::Exec_Cmd(on ? "/system/bin/rs4-torch off" : "/system/bin/rs4-torch on") == 0)
				DataManager::SetValue("of_flash_on", on ? "0" : "1");
			else
				gui_print_color("warning", "Flashlight is not available\\n");
			return 0;
		}
"""),
    ("twrpinstall/twinstall.cpp",
     """			gui_warn("flash_ab_reboot=To flash additional zips, please reboot recovery to switch to the updated slot.");
""", """			gui_warn("flash_ab_reboot=To flash additional zips, please reboot recovery to switch to the updated slot.");
			// S666LN: keep OrangeFox in the slot that was just installed.
			if (ret_val == INSTALL_SUCCESS && DataManager::GetIntValue("tw_auto_reflashtwrp") == 1) {
				twrpRepacker repacker;
				repacker.Flash_Current_Twrp();
			}
"""),
)


def main():
    texts = {}
    for name, old, new in CHANGES:
        path = ROOT / name
        text = texts.get(path) or path.read_text()
        if new not in text:
            if text.count(old) != 1:
                raise SystemExit(f"RS4: unexpected OrangeFox source in {path}")
            text = text.replace(old, new)
        texts[path] = text
    for path, text in texts.items():
        if text != path.read_text():
            path.write_text(text)
        print("RS4: patched", path)


if __name__ == "__main__":
    main()
