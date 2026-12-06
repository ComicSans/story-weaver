/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/.
 *
 * Copyright 2026 Tobias Reithmeier
 */

import XCTest
import StoryWeaver
@testable import StoryWeaverDemo

@MainActor
final class StoryWeaverDemoTests: XCTestCase {
    func testEveryShelfBookOpensInJavaScriptCore() throws {
        for name in Books.all {
            let directory = try XCTUnwrap(Books.directory(name), "Missing bundled book: \(name)")
            let story = try Story(bundle: directory, seed: 7)
            XCTAssertFalse(try story.save().isEmpty, name)
        }
    }

    func testSaveRestoresThePageAndStatsOnIOS() throws {
        let directory = try XCTUnwrap(Books.directory("thornwood-book"))
        let story = try Story(bundle: directory, seed: 7)
        try story.begin([["sword"]])
        let node = story.view.node
        let stats = story.view.stats.map { $0.value }
        let text = story.view.text.map { $0.text }
        let save = try story.save()
        try story.choose(0)
        XCTAssertNotEqual(story.view.node, node)
        try story.load(save)
        XCTAssertEqual(story.view.node, node)
        XCTAssertEqual(story.view.stats.map { $0.value }, stats)
        XCTAssertEqual(story.view.text.map { $0.text }, text)
    }
}
