# Photo albums

The gallery is a static GitHub Pages site, so it cannot automatically discover
new files in these folders. To add a photo:

1. Copy the image into its album folder.
2. For the Outdoors or Running album, add the filename to the corresponding
   `outdoorsPhotoFiles` or `runningPhotoFiles` list in `gallery.js`. For Hiking,
   add a photo object to that album's `photos` array with its relative `src`,
   and descriptive `alt` text.
3. Commit and push the image and manifest change. The gallery will include it
   the next time GitHub Pages publishes the site.

Photos are displayed in a 9:16 portrait frame and cropped to fill it.

Open a photo in the enlarged viewer to copy or download it. Both actions
include an `@gafurmp` watermark in the bottom-right corner of the exported
photo.
