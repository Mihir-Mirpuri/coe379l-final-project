import Gate
import Gate.Json

def runOne : IO Unit := do
  let out ← try
      let input ← (← IO.getStdin).readToEnd
      pure (showResult (runGate input))
    catch _ =>
      pure (showResult (failClosed .handToRep))
  IO.println out

def runBatch : IO Unit := do
  let input ← (← IO.getStdin).readToEnd
  let stdout ← IO.getStdout
  for line in input.splitOn "\n" do
    unless line.all Char.isWhitespace do
      stdout.putStrLn (showResult (runGate line))

def main (args : List String) : IO UInt32 := do
  if args == ["--batch"] then
    runBatch
  else
    runOne
  pure 0
