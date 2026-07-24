on run
	set projectRoot to do shell script "dirname " & quoted form of POSIX path of (path to me)
	set cmdFile to projectRoot & "/启动 WeChat Hide.command"
	do shell script "open " & quoted form of cmdFile
end run
