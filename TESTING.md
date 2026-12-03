# bunny hop hands-on test plan

Start with the four checks under **First pass**. Allow about 10 minutes after setup. Judge a hop by the window you can see and type into on the Mac. A pink tile on the phone alone can hide a focus bug.

## Set up disposable targets

1. Use the current test build for each platform on the same local network. Record the Mac version from its menu and the Android version from **App info**. The versions can differ. Open the deck and look for the green connection dot.
2. Run the following in a fresh iTerm tab outside tmux to create scratch windows `A` and `B`. Put that iTerm window on Desktop 2.

   ```sh
   tmux new-session -d -s hop-qa -n A &&
     tmux new-window -d -t 'hop-qa:' -n B &&
     tmux attach-session -t hop-qa
   ```

   In each scratch window, run `tmux display-message -p '#{session_name} / #{window_name} / #{window_id}'` once. Leave the output visible. The `@…` identifies that window even after a rename.
3. Use **+** beside the page names to create a **Live tmux windows** page named `QA Live`. Choose `hop-qa` by its session name and iTerm location. A sole attached client is selected automatically. If you created the page offline, tap **Choose tmux session** on the page after connecting. Create a **Blank page** named `QA Pins`. Tap the last **+** tile in its grid, choose **tmux window**, then pin `A` from `hop-qa`. Repeat for `B`. The add tile should follow the pins after each addition.
4. Open a scratch Brave window on each Desktop. Pin the Desktop 2 window on `QA Pins` while it has a distinctive title. Call the button `Brave QA`. Then show the same page in both windows, with an extra background tab only in the Desktop 2 window. That tab is your visible marker.

## First pass

- [ ] **Find the exact iTerm tab across Desktops.** On `QA Live`, tap `B` while in `A`. Set tmux back to `A` and repeat from a different iTerm tab in the same window, then from another iTerm window on Desktop 1. Each tap should bring the Desktop 2 iTerm window to the front, select its tmux tab and reveal the marker for `B`. Also try from Desktop 1 with `B` already selected on Desktop 2. If it misses, note which of those three steps succeeded.
- [ ] **Distinguish two Brave windows with the same title.** From Brave on Desktop 1, tap `Brave QA`. Check for the extra tab. Minimize that Desktop 2 window, switch to another app on Desktop 1 and repeat. The same pinned window should return to the front both times.
- [ ] **Change your mind mid-hop.** On `QA Pins`, quickly tap `B → A → Brave QA`, then `Brave QA → A → B`. Repeat five times. Each sequence should settle on the last tap and stay there. Count wrong landings and second taps. Compare the first hop after waking the phone with the next few. Time from tap to visible Mac focus if a hop feels slow.
- [ ] **Rename with Done and Save.** With `A` frontmost, long-press `B` on `QA Live`, enter `Build #2 🐇` and press the keyboard’s **Done**. Check `tmux list-windows` on the Mac and the button on `QA Pins`. Long-press that pinned button, choose **Rename tmux window**, change it back to `B` and tap **Save**. Both pages and tmux should agree after each edit. The Mac should stay on `A`.

## Try the failures that are easy to miss

- [ ] **Two live pages with an identically named window.** In another fresh iTerm tab, run `tmux new-session -s hop-qa-other -n A`. Leave both clients attached. Create a live page named `QA Other` and choose `hop-qa-other`. Swipe between `QA Live` and `QA Other` and tap each page’s live `A`. Check the session and window ID on the Mac. Long-press a live page name and open **Choose tmux session**. Its own session should be checked. Cancel to continue.
- [ ] **Mix sessions on one page.** On `QA Other`, tap the grid’s **+** tile and pin `B` from `hop-qa`. Tap this pin, then the live `A` beside it. They should hop to `hop-qa / B` and `hop-qa-other / A` respectively. Long-press the pin, rename `B` to `Build`, and check the new name on `QA Live` and `QA Pins`. Change it back before continuing.
- [ ] **Move a pinned iTerm tab.** On `QA Pins`, use **+ → iTerm tab** to pin the scratch tab itself. Drag that tab to another iTerm window, leave a different tab at the old position, and tap the pin. Look for the same scratch terminal in its new window.
- [ ] **Close a target while its rename box is open.** Create a third scratch tmux window named `Spare` and pin it. Open its rename box and type `Should stay a draft`. On the Mac, close only that scratch window and create a new one named `Spare`. Now tap **Save**. Expect an error with the draft still editable. The replacement should still be named `Spare`. Cancel, tap the old pin and check for an unavailable-window error.
- [ ] **Lose Wi-Fi during an edit.** Start renaming `B`. Take only the phone offline before sending the edit and wait for it to lose the Mac connection. After ten seconds, the Mac menu should show the phone’s name and **Offline**. Tap **Save**. The editor should keep the draft. Restore the same Wi-Fi and check the Mac before pressing **Save** again. The old name should still be there. One explicit retry should apply the new name, with the original pairing intact.
- [ ] **Watch Claude while working in a different window.** On `QA Pins` and `QA Live`, use the grid’s **+ → tmux window** to pin the same window from your usual Claude Code session. Compare a running turn, a visible permission or question prompt, and a session back at its prompt. Look for blue **Working**, amber **Needs input**, and green **Ready**. Switch focus and swipe between the two pages. Activity should follow Claude on both pins, including when `QA Live` is showing windows from `hop-qa`. The pink outline should follow tmux selection on the live page. A plain shell should have no Claude dot. Note any stale label, its duration, or colours that feel too similar.
- [ ] **Quit a whole app and replace a window.** With the Mac app picker open, open Calculator on the Mac, tap **Refresh**, and pin the whole app. Quit it and tap its pin. Expect a phone error and Calculator to stay closed. Reopen it manually and retry. Separately, close the scratch Brave window and create one with the same title. Its old window pin should report closure. Pin the replacement and verify the new button.

## On your next normal workday

- [ ] **Swipes, rotation and wake.** Swipe between the QA pages starting directly on a tile. The page should change once and the Mac should keep its focus. Open a rename box, type a draft and rotate the phone before saving. Check the draft, keyboard and Save button. Lock and unlock the phone, then try one hop. Record a lost draft separately from a lost saved name or page.
- [ ] **Restart and update.** Note the selected page, page order, each live page’s tmux session and a few pin labels. Quit and reopen the Mac companion, then reopen the phone app. Repeat after the next in-place phone update. Verify pairing, the two live sessions, and a mixed-session pin. Some individual Mac window pins use temporary Accessibility references. After a companion restart, you may need to pin those windows again.
- [ ] **Switch chats inside an app.** If you use Codex or Claude chat pins, start in a different chat in the same open app, then tap the pin. Check a recognizable message in the target chat. Repeat from another Desktop. Opening the app is only the first part of the hop.
- [ ] **Hop, then dictate.** With an empty scratch document open, tap its window pin and immediately tap **Dictate** once. Check that the document has focus and Superwhisper starts recording on the Mac. Tap **Dictate** once more and check that recording stops.
- [ ] **Disconnect and pair again, last.** With both devices handy, choose **Disconnect…** in the Mac menu and cancel once. Verify a hop still works. Repeat and confirm. The phone should offer pairing and its old buttons should lose control of the Mac. Scan a fresh QR code, check your saved pages and tap a pin for an open scratch window.

Return to your usual page when finished. Long-press each QA page to delete it if desired, and close the scratch windows you created.

## When something breaks

Send the test name, starting Desktop/app/tab, button sequence, expected and actual destination, exact phone error, and how often it happened. A single wrong-window hop or rename is worth reporting. For a slow hop, include whether the phone had just woken.

> **Brave with duplicate titles, 2 of 5 attempts.** Started in Brave on Desktop 1. Tapped Brave QA once. Expected Desktop 2 with the extra tab. Desktop 1 stayed visible. The phone showed no error. The second tap worked.
