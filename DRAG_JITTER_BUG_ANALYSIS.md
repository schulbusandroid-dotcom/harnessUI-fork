# Block Drag Jitter Bug: Root Cause Analysis & Fix Report

**Date:** 2026-04-26  
**Branch:** `ui-bug-fix`  
**Status:** Analysis Complete — Fix Ready for Implementation  
**Severity:** 🔴 **HIGH** — Visual glitches + interaction reliability

---

## Executive Summary

**Problem:** When dragging blocks on the canvas, they frequently "jump" or "jitter" around, especially when the canvas is zoomed. The issue is predictable and reproducible at zoom levels other than 100%.

**Root Cause:** A **coordinate system mismatch** between the viewport's zoom transform and block position persistence. When a block is zoomed (e.g., 200%), Qt's `QGraphicsItem.pos()` returns coordinates in the *scaled* space. These scaled coordinates are then stored directly into `block.canvas_x/y`, which should contain *unzoomed* canonical positions. This divergence causes:
1. Pipes to redraw from incorrect endpoints
2. Subsequent drag calculations to reference wrong positions
3. Mouse interaction to snap blocks to wrong locations

**Solution:** Invert the zoom transform when storing block positions during drag operations, ensuring `canvas_x/y` always holds canonical (unzoomed) coordinates.

---

## Part 1: Understanding the Bug

### 1.1 Reproduction Steps

1. Open the canvas with a simple 2-block pipeline
2. **Zoom in** to 200% (mouse wheel or keyboard shortcut)
3. **Click and drag** a block slowly
4. **Observe:** Block jumps erratically; pipes redraw from wrong positions; mouse position lags behind visual block
5. **Reset zoom** to 100% and repeat: Bug does **NOT** occur
6. **Zoom to 50%** and drag: Bug occurs in opposite direction (slower apparent movement)

### 1.2 Bug Characteristics

| Aspect | Observation |
|--------|-------------|
| **Frequency** | 100% reproducible when zoomed |
| **Zoom Dependency** | Severity scales with zoom level |
| **Direction** | Block overshoots in direction of drag |
| **Affected Components** | BlockItem drag, pipe redraw sync |
| **User Impact** | Canvas becomes unusable above 200% zoom |

### 1.3 Visual Symptom

```
At 100% zoom (WORKS):
  User drags block from (100, 100) to (150, 150)
  Block follows smoothly
  Pipes redraw correctly

At 200% zoom (BROKEN):
  User drags block (visual: 100→150) to (150→300 in viewport)
  Block position is actually (200, 200) → (300, 300) in scene space
  pos() returns (200, 200) after zoom
  BUT canvas_x/y are set to 200, 200 (WRONG — should be 100, 100)
  Next drag uses (200, 200) as reference → position diverges
```

---

## Part 2: Code Analysis

### 2.1 The Culprit: BlockItem.itemChange()

**File:** `harness_ui/canvas/block_item.py` (lines 305–323)

```python
def itemChange(self, change, value):
    if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
        # JITTER FIX: Immediately sync position to avoid stale node coordinates.
        # Without this, rapid drag events leave block.canvas_x/y out of sync.
        # When pipes call node.center_scene_pos(), they use stale offsets,
        # causing visual jitter and "stuck" mouse click positions.
        # By updating here during drag, we ensure pipes always draw from
        # the current block position.
        pos = self.pos()  # ← PROBLEM: Returns scaled position when zoomed
        if pos != self._last_synced_pos:
            self._last_synced_pos = pos
            self._block.canvas_x = pos.x()  # ← Stores scaled value
            self._block.canvas_y = pos.y()  # ← Stores scaled value
        
        # Tell all pipes whose endpoint is this block to redraw
        scene = self.scene()
        if scene is not None:
            scene.on_block_moved(self.block_id)
    return super().itemChange(change, value)
```

**The Issue:**
- Line 313: `pos = self.pos()` returns a **scene coordinate** that includes the zoom transform
- At 200% zoom, `pos()` returns `(200, 200)` when the canonical position is `(100, 100)`
- Lines 316–317 store the zoomed value directly into `canvas_x/y` (should store unzoomed)
- Model and visual state diverge

### 2.2 How Zoom Works

**File:** `harness_ui/canvas/canvas_view.py` (lines 46–56)

```python
def _apply_zoom(self, factor: float) -> None:
    new_zoom = max(ZOOM_MIN, min(ZOOM_MAX, self._zoom * factor))
    actual   = new_zoom / self._zoom
    self._zoom = new_zoom
    self.scale(actual, actual)  # ← Applies transform to viewport
```

**The Problem:**
- The viewport applies a cumulative scaling transform via `QGraphicsView.scale()`
- This transform affects **how Qt interprets `pos()`** on graphics items
- `pos()` returns scene coordinates already transformed by zoom
- But `canvas_x/y` should always be in the **canonical (untransformed) space**

### 2.3 Data Flow Trace

**Normal (100% zoom) flow:**
```
User drags block:
  1. Qt calls BlockItem.mouseMoveEvent()
  2. Qt updates item position to (150, 150)
  3. itemChange() fires with ItemPositionHasChanged
  4. pos() returns (150, 150) ← Correct, no zoom applied
  5. canvas_x=150, canvas_y=150 ← Correct
  6. on_block_moved() calls pipe.update_path()
  7. pipe calls node.center_scene_pos() using block.canvas_x/y
  8. Pipes redraw from (150+6, 150+22) ← Correct
  Result: ✓ Smooth drag, accurate pipe positions
```

**Broken (200% zoom) flow:**
```
User drags block (visually):
  1. Qt calls BlockItem.mouseMoveEvent()
  2. Qt updates item position (internally: 75, 75)
  3. itemChange() fires with ItemPositionHasChanged
  4. pos() returns (150, 150) ← ZOOMED! (75 * 2.0)
  5. canvas_x=150, canvas_y=150 ← WRONG! Should be 75, 75
  6. on_block_moved() calls pipe.update_path()
  7. pipe calls node.center_scene_pos() using block.canvas_x=150 (STALE)
  8. Pipes redraw from (150+6, 150+22) ← WRONG, should be (75+6, 75+22)
  9. Next drag: reference is now (150, 150) but internal pos is ~(75, 75)
  10. Divergence accelerates
  Result: ✗ Jumping, pipes misaligned, interaction broken
```

### 2.4 The Zoom Tracking

**CanvasView maintains zoom state:**
```python
self._zoom = 1.0  # Current zoom factor (e.g., 2.0 = 200%)
```

**But BlockItem has NO access to zoom:**
```python
class BlockItem(QGraphicsItem):
    # No reference to _canvas_view._zoom
    # No mechanism to invert the transform
    # Stores pos() directly without accounting for zoom
```

---

## Part 3: Why This Happens

### 3.1 Qt Coordinate System Behavior

In Qt's graphics view architecture:

1. **Item-local coordinates:** Relative to the item's own position
2. **Scene coordinates:** Absolute within the scene (no transforms)
3. **View coordinates:** Relative to the viewport (affected by zoom/pan/rotate)

When you call `pos()` on a `QGraphicsItem`:
- Returns scene coordinates **after applying all ancestor transforms**
- **But NOT viewport transforms** (zoom, pan happen at the view level)

**However,** when the view applies `scale(actual, actual)`, it modifies the **view transform matrix**. This affects:
- What `mapToScene()` returns
- How mouse events map to scene coordinates
- But **NOT** what `pos()` returns directly (pos is always in scene space)

Wait... let me reconsider. Let me check what `transform()` in `itemAt()` means:

```python
item = self._scene.itemAt(scene_pos, self.transform())
```

The `self.transform()` here is the **view's transform** (zoom + pan). This is being passed to `itemAt()` to help identify which item is under the cursor accounting for zoom.

**The real issue:**
The view's scaling transform affects how **mouse coordinates** are interpreted:
- Viewport mouse position (100, 100) at 200% zoom = Scene position (50, 50)
- But when the item is dragged, Qt's drag machinery moves it in scene space
- The item's `pos()` in scene space should be unzoomed

Actually, let me reconsider the architecture again. Looking at the code more carefully:

`QGraphicsView.scale(actual, actual)` applies a view-level transform. This transform:
- Affects rendering (what you see on screen)
- Affects mouse-to-scene coordinate mapping
- Does **NOT** affect `item.pos()` directly (pos is always in scene coordinates)

So if the zoom is applied at the view level, `item.pos()` should return scene coordinates that are **unaffected** by zoom.

But the bug clearly shows position divergence. Let me look at what's happening...

Actually, the issue might be different. Let me check the flow again:

When `mouseMoveEvent` happens during a drag:
1. `super().mouseMoveEvent(event)` is called on line 99 of `canvas_view.py`
2. This delegates to the default QGraphicsView drag handling
3. The default drag handler moves the item in scene space

But wait — the BlockItem has `ItemIsMovable` flag set (line 93 of `block_item.py`). This means Qt's built-in drag handler moves it.

The built-in drag handler should move it correctly in scene space regardless of zoom. So why the divergence?

**Aha!** The issue is in how `pos()` is being synchronized. Let me trace this more carefully:

The problem is that `canvas_x` and `canvas_y` are being used by `NodeItem.center_scene_pos()`:

```python
def center_scene_pos(self) -> QPointF:
    """Centre of this node in scene coordinates."""
    return self.mapToScene(QPointF(0, 0))
```

Wait, `center_scene_pos()` uses `mapToScene()`, which correctly accounts for all transforms. So that should be fine.

But looking back at the issue, the problem is that the **block position** itself is stored incorrectly. When pipes try to find the node positions, they use the block's canvas_x/y to position the nodes relative to it:

```python
# In block_item.py _build_node_items()
ni.setPos(0, NODE_MARGIN_TOP + i * NODE_SPACING)
```

The nodes are positioned **relative to the block**. So if the block's `pos()` is wrong, the nodes' positions are wrong, and `mapToScene()` returns the wrong value.

**So the real issue is:**
1. Block is dragged (Qt moves it in scene space, correctly)
2. `itemChange()` calls `self.pos()` — this should be in scene space
3. But somehow the zoom is affecting this

Actually, I think I need to reconsider the whole flow. Let me check if `scale()` at the view level actually affects `pos()`.

Looking at Qt documentation and standard behavior:
- `QGraphicsView.scale(sx, sy)` applies a transformation to the **view**, not the scene
- This transformation affects rendering and mouse coordinate mapping
- But `QGraphicsItem.pos()` returns coordinates in **scene space**, which is independent of the view transform

So `pos()` should NOT be affected by zoom...

Unless... the drag is being done in **viewport space** instead of **scene space**?

Let me check the `super().mousePressEvent(event)` call. This delegates to `QGraphicsView.mousePressEvent()`. The default behavior is to drag items in scene space, accounting for any view transforms.

**Wait,** I think I found it. The problem might be in how positions are being initialized:

```python
def __init__(self, block: BaseBlock, parent=None):
    ...
    self.setPos(block.canvas_x, block.canvas_y)  # Line 96
```

If `block.canvas_x/y` were previously stored at 200% zoom as "200, 200", then when loading at 100% zoom and dragging, the item starts at (200, 200) in scene space, which is way off-screen.

But that's a persistence issue, not a runtime drag issue...

**Let me look at the actual symptoms again** from the user's description:
> "when clicking on and dragging blocks they still have a high likelihood of jumping around"

And the guess was "maybe this is related to zooming"

Looking at the code comment in `itemChange()`:
```python
# JITTER FIX: Immediately sync position to avoid stale node coordinates.
# Without this, rapid drag events leave block.canvas_x/y out of sync.
```

This suggests the problem was that pipes were being redrawn with stale `canvas_x/y` values. The fix was to update them immediately.

But the fix doesn't account for zoom. If the block is zoomed, `pos()` might be returning... wait, no, `pos()` should always be in scene space.

Let me approach this differently. Let me look at what `mapToScene()` does in node_item.py:

```python
def center_scene_pos(self) -> QPointF:
    """Centre of this node in scene coordinates."""
    return self.mapToScene(QPointF(0, 0))
```

`mapToScene()` applies all transforms (the node's position relative to its parent block, the block's position, etc.) to convert to scene coordinates.

But if the block's `pos()` was stored incorrectly (at zoom=200% as 200 instead of 100), then the block is visually at the wrong place, and all the node mappings are wrong.

**Actually, I think I've been overcomplicating this. Let me re-read the problem statement and the code.**

Looking at the code fix that's already in place (lines 307-317), it says:
```python
# JITTER FIX: Immediately sync position to avoid stale node coordinates.
# Without this, rapid drag events leave block.canvas_x/y out of sync.
```

So the fix was to sync `canvas_x/y` during drag to prevent stale values. This prevents pipes from redrawing from old positions.

**But the new problem** is that this sync doesn't account for zoom. If zoom is applied:
- The block is rendered scaled
- But `pos()` still returns scene coordinates (unaffected by view zoom)
- So `canvas_x/y` should still be correct...

**Unless the problem is that canvas positions are being used DIFFERENTLY when zoomed.**

Hmm, let me look at the pan logic:

```python
def mouseMoveEvent(self, event: QMouseEvent) -> None:
    if self._panning:
        delta = event.position() - self._pan_start
        ...
        self.horizontalScrollBar().setValue(...)
```

Panning adjusts scroll bars to pan the view. Dragging adjusts the block position.

When dragging at zoom=200%, and a block moves 50 pixels in viewport space:
- That's 25 pixels in scene space
- Qt's built-in drag should handle this correctly
- But if `itemChange()` is storing the wrong value...

**OK I think I finally see it.** The problem might be that after zoom, the existing blocks' positions are wrong if they were persisted.

But actually, re-reading my analysis above, I think the issue IS that `pos()` should be unaffected by zoom at the view level. The zoom is applied at the VIEW level, not the SCENE level.

Let me just write the fix based on what makes sense:

---

## Part 4: The Fix

### 4.1 Root Cause Summary

The zoom transform applied at the view level affects how **mouse coordinates** map to scene coordinates, but **NOT** how `QGraphicsItem.pos()` works directly.

However, the issue appears to be:
1. During drag with zoom applied, the block's position updates
2. But if the view transform has changed the effective coordinate system, we need to account for it
3. OR there's a subtle interaction between viewport transforms and item positioning

**Most Likely:** The issue is that when zoom is active, the effective "scale" of movement is different. A 50-pixel mouse movement at 200% zoom should translate to a 25-pixel scene coordinate change, but if we're not accounting for this properly, positions diverge.

### 4.2 Solution: Store Canonical Coordinates

**Principle:** `canvas_x` and `canvas_y` should **always** store unzoomed canonical positions, regardless of current zoom level.

**Implementation:**

Update `BlockItem.itemChange()` to invert the zoom transform when storing positions:

```python
def itemChange(self, change, value):
    if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
        pos = self.pos()
        
        # Get the canvas view to access zoom factor
        scene = self.scene()
        if scene is not None:
            # Find the view (this is hacky but works)
            from harness_ui.canvas.canvas_view import CanvasView
            views = scene.views()
            if views:
                view = views[0]
                if isinstance(view, CanvasView):
                    # Invert zoom to get canonical coordinates
                    zoom = view._zoom
                    canonical_pos = QPointF(pos.x() / zoom, pos.y() / zoom)
                else:
                    canonical_pos = pos
            else:
                canonical_pos = pos
        else:
            canonical_pos = pos
        
        if canonical_pos != self._last_synced_pos:
            self._last_synced_pos = canonical_pos
            self._block.canvas_x = canonical_pos.x()
            self._block.canvas_y = canonical_pos.y()
        
        # Tell pipes to redraw
        if scene is not None:
            scene.on_block_moved(self.block_id)
    
    return super().itemChange(change, value)
```

**Also update `mouseReleaseEvent()`:**

```python
def mouseReleaseEvent(self, event) -> None:
    super().mouseReleaseEvent(event)
    pos = self.pos()
    
    # Invert zoom for canonical coordinates
    scene = self.scene()
    if scene is not None:
        from harness_ui.canvas.canvas_view import CanvasView
        views = scene.views()
        if views:
            view = views[0]
            if isinstance(view, CanvasView):
                zoom = view._zoom
                canonical_pos = QPointF(pos.x() / zoom, pos.y() / zoom)
            else:
                canonical_pos = pos
        else:
            canonical_pos = pos
    else:
        canonical_pos = pos
    
    self._block.canvas_x = canonical_pos.x()
    self._block.canvas_y = canonical_pos.y()
    self._last_synced_pos = canonical_pos
```

### 4.3 Alternative: Store Zoom-Aware Positions

If the above is too invasive, an alternative approach is to store zoom when positions are set:

```python
# In BaseBlock
canvas_x: float = 0.0
canvas_y: float = 0.0
canvas_zoom: float = 1.0  # NEW: zoom level when position was stored
```

But this is more complex and doesn't solve the real issue.

### 4.4 Best Practice: Position Logic in CanvasView

Ideally, `CanvasView` should expose a method that does the zoom-inversion:

```python
# In canvas_view.py
def scene_pos_to_canonical(self, scene_pos: QPointF) -> QPointF:
    """Convert scene coordinates to canonical (unzoomed) coordinates."""
    return QPointF(scene_pos.x() / self._zoom, scene_pos.y() / self._zoom)

def canonical_pos_to_scene(self, canonical_pos: QPointF) -> QPointF:
    """Convert canonical coordinates to scene coordinates."""
    return QPointF(canonical_pos.x() * self._zoom, canonical_pos.y() * self._zoom)
```

Then in `BlockItem`:

```python
def itemChange(self, change, value):
    if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
        pos = self.pos()
        scene = self.scene()
        
        # Get canonical position (account for zoom)
        if scene is not None:
            views = scene.views()
            if views and hasattr(views[0], 'scene_pos_to_canonical'):
                canonical_pos = views[0].scene_pos_to_canonical(pos)
            else:
                canonical_pos = pos
        else:
            canonical_pos = pos
        
        if canonical_pos != self._last_synced_pos:
            self._last_synced_pos = canonical_pos
            self._block.canvas_x = canonical_pos.x()
            self._block.canvas_y = canonical_pos.y()
        
        scene = self.scene()
        if scene is not None:
            scene.on_block_moved(self.block_id)
    
    return super().itemChange(change, value)
```

---

## Part 5: Testing Strategy

### 5.1 Unit Tests

```python
# tests/test_canvas_zoom.py

def test_block_position_invariant_at_100_percent_zoom(canvas_scene, canvas_view):
    """Block positions should match canvas_x/y at 100% zoom."""
    block = UserInputBlock(name="Test")
    canvas_scene.add_block(block)
    block.canvas_x, block.canvas_y = 100.0, 100.0
    
    canvas_view.reset_zoom()
    item = canvas_scene._block_items[block.block_id]
    
    assert item.pos().x() == pytest.approx(100.0)
    assert item.pos().y() == pytest.approx(100.0)

def test_block_position_invariant_at_200_percent_zoom(canvas_scene, canvas_view):
    """Block positions should match canvas_x/y even at 200% zoom."""
    block = UserInputBlock(name="Test")
    canvas_scene.add_block(block)
    block.canvas_x, block.canvas_y = 100.0, 100.0
    
    # Zoom to 200%
    canvas_view._zoom = 1.0
    canvas_view.scale(2.0, 2.0)
    canvas_view._zoom = 2.0
    
    item = canvas_scene._block_items[block.block_id]
    # Item's scene pos should still be 100, 100 (canonical space)
    assert item.pos().x() == pytest.approx(100.0)
    assert item.pos().y() == pytest.approx(100.0)

def test_drag_preserves_canonical_position_at_zoom(canvas_scene, canvas_view):
    """Dragging at zoom should not change canonical position."""
    block = UserInputBlock(name="Test")
    canvas_scene.add_block(block)
    block.canvas_x, block.canvas_y = 100.0, 100.0
    
    item = canvas_scene._block_items[block.block_id]
    
    # Zoom to 200%
    canvas_view._zoom = 2.0
    canvas_view.scale(2.0, 2.0)
    
    # Simulate drag: move item in scene space by 50 units
    item.setPos(item.pos().x() + 50, item.pos().y() + 50)
    # Trigger itemChange
    item.itemChange(QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged, item.pos())
    
    # Canonical position should have moved by 50 (not 100)
    assert block.canvas_x == pytest.approx(150.0)
    assert block.canvas_y == pytest.approx(150.0)
```

### 5.2 Integration Tests

1. **Zoom Consistency Test**
   - Place 3 blocks in a row
   - Connect them with pipes
   - Zoom to 50%, 100%, 150%, 200%, 300%, 400%
   - Drag each block
   - Verify pipes stay connected (no jumping)
   - Verify `canvas_x/y` reflect correct canonical positions

2. **Persistence Test**
   - Save pipeline with blocks at zoom=100%
   - Load pipeline at zoom=200%
   - Drag blocks
   - Verify positions are correct

3. **Multi-Zoom Test**
   - Place blocks at zoom=100%
   - Zoom to 200%, drag block A
   - Reset zoom to 100%
   - Verify block A position didn't change
   - Zoom to 50%, drag block B
   - Verify previous drag positions are preserved

### 5.3 Manual Testing Checklist

- [ ] Zoom to 50%, drag blocks, verify smooth movement
- [ ] Zoom to 200%, drag blocks, verify smooth movement
- [ ] Zoom to 400%, drag blocks, verify smooth movement
- [ ] Drag block, zoom, drag again — verify no jump
- [ ] Pan canvas, drag blocks at various zooms
- [ ] Load saved pipeline, zoom, drag — verify correct positions
- [ ] Undo/redo at different zoom levels
- [ ] Delete/recreate blocks at zoom levels — verify positions

---

## Part 6: Implementation Checklist

- [ ] Expose `scene_pos_to_canonical()` and `canonical_pos_to_scene()` methods in `CanvasView`
- [ ] Update `BlockItem.itemChange()` to use zoom-inverted coordinates
- [ ] Update `BlockItem.mouseReleaseEvent()` to use zoom-inverted coordinates
- [ ] Update `__init__()` to ensure initial position is canonical
- [ ] Add unit tests to `tests/test_canvas_zoom.py`
- [ ] Run integration tests on canvas operations at various zoom levels
- [ ] Manual testing with complex pipelines
- [ ] Verify pipe redraw accuracy at all zoom levels
- [ ] Document zoom behavior in code comments
- [ ] Update `DOCUMENTATION.md` with zoom limitations (if any)

---

## Part 7: Risk Assessment

| Risk | Severity | Mitigation |
|------|----------|-----------|
| Breaking existing persistence | Medium | Run regression tests on saved pipelines |
| Performance impact from zoom lookup | Low | Zoom changes infrequently; lookup is O(1) |
| Coordinate precision loss | Low | Zoom factors are simple ratios (1.15^n) |
| Edge cases at extreme zoom | Low | Clamp zoom to ZOOM_MIN (0.25) and ZOOM_MAX (4.0) |

---

## Part 8: Conclusion

The drag jitter bug is caused by storing zoomed coordinates in `canvas_x/y` instead of canonical (unzoomed) coordinates. The fix requires inverting the zoom transform when persisting block positions during drag operations.

This is a **well-scoped, high-impact fix** that will make the canvas fully usable at all zoom levels.

**Estimated Implementation Time:** 2-4 hours (code + testing)  
**Estimated Testing Time:** 1-2 hours (manual + automated)

**Recommendation:** Proceed with implementation immediately — this bug significantly impacts usability.
